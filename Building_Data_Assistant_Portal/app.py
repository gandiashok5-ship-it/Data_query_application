import os,re,json,urllib.request
from collections import Counter
from flask import Flask,request,jsonify,render_template
from rdflib import Graph,Literal
from rdflib.namespace import RDF,RDFS
app=Flask(__name__); app.config["MAX_CONTENT_LENGTH"]=20*1024*1024
G=Graph(); NAME=None; LOADED=False

def local(x):
 s=str(x)
 for sep in ("#","/"):
  if sep in s: s=s.rstrip("/").rsplit(sep,1)[-1]
 return s.rsplit(":",1)[-1]
def human(x): return re.sub(r"(?<!^)(?=[A-Z])"," ",local(x)).replace("_"," ")
def stats(g):
 return {"triples":len(g),"subjects":len(set(g.subjects())),"predicates":len(set(g.predicates())),"types":len(set(g.objects(None,RDF.type)))}
def groups(g):
 out={"sensors":[],"equipment":[],"spaces":[],"other":[]}; tm={}
 for s,_,o in g.triples((None,RDF.type,None)): tm.setdefault(s,[]).append(human(o).lower())
 for s in set(g.subjects()):
  labels=list(g.objects(s,RDFS.label)); name=str(labels[0]) if labels else human(s)
  text=" ".join(tm.get(s,[])+[name,str(s)]).lower()
  sensor_terms=("sensor","temperature","thermostat","humidity","occupancy","dew point","co2","carbon dioxide","air quality","meter","setpoint","alarm","level","pressure","flow")
  k="sensors" if any(x in text for x in sensor_terms) else "spaces" if any(x in text for x in ("room","zone","space","floor","building")) else "equipment" if any(x in text for x in ("equipment","ahu","vav","fan","pump","boiler","chiller","unit","hvac")) else "other"
  out[k].append({"name":name,"uri":str(s),"types":tm.get(s,[])[:3]})
 return {k:v[:100] for k,v in out.items()}
def type_counts(g):
 c=Counter(human(o) for o in g.objects(None,RDF.type)); return c.most_common(20)
def matching_components(g, terms, excluded=()):
 out=[]
 for s in set(g.subjects()):
  labels=list(g.objects(s,RDFS.label)); name=str(labels[0]) if labels else human(s)
  types=[human(o) for o in g.objects(s,RDF.type)]
  text=" ".join([name.lower(),str(s).lower()," ".join(t.lower() for t in types)])
  if any(term in text for term in terms) and not any(term in text for term in excluded):
   out.append({"name":name,"uri":str(s),"types":types[:3]})
 return sorted(out,key=lambda x:x["name"].lower())

def all_sensors(g):
 sensor_terms=("sensor","temperature","thermostat","humidity","occupancy","dew point","co2","carbon dioxide","air quality","meter","setpoint","alarm","level","pressure","flow")
 excluded=("sensor network","sensor platform")
 out=[]
 for s in set(g.subjects()):
  labels=list(g.objects(s,RDFS.label)); name=str(labels[0]) if labels else human(s)
  types=[human(o) for o in g.objects(s,RDF.type)]
  text=" ".join([name.lower(),str(s).lower()," ".join(t.lower() for t in types)])
  if any(term in text for term in sensor_terms) and not any(term in text for term in excluded):
   out.append({"name":name,"uri":str(s),"types":types[:3]})
 return sorted(out,key=lambda x:x["name"].lower())

def rooms_and_zones(g):
 return matching_components(g, ("room","zone","space","floor"), ("sensor","equipment","ahu","vav","fan","pump","boiler","chiller","meter","temperature","humidity","occupancy"))
def search(g,term,limit=30):
 out=[]; seen=set()
 for s,p,o in g:
  if term.lower() in " ".join([str(s),str(p),str(o),human(s),human(p),human(o)]).lower():
   key=(str(s),str(p),str(o))
   if key not in seen:
    seen.add(key); out.append({"subject":human(s),"subject_uri":str(s),"predicate":human(p),"predicate_uri":str(p),"object":human(o),"object_uri":str(o)})
   if len(out)>=limit: break
 return out
def llm_query(question,g):
 endpoint=os.getenv("OPENAI_BASE_URL","https://api.openai.com/v1/chat/completions")
 key=os.getenv("OPENAI_API_KEY")
 if not key:return None,"LLM API key is not configured."
 prefixes="\n".join(f"{p}: <{ns}>" for p,ns in g.namespaces())
 types="\n".join(f"- {n}: {c}" for n,c in type_counts(g))
 entities="\n".join("- "+human(s)+" | "+str(s) for s in list(set(g.subjects()))[:100])
 triples="\n".join(f"- {s.n3()} {p.n3()} {o.n3()}" for s,p,o in sorted(g,key=lambda t:tuple(map(str,t)))[:200])
 body={"model":os.getenv("OPENAI_MODEL","gpt-4o-mini"),"temperature":0,"messages":[{"role":"system","content":"Generate exactly one read-only SPARQL SELECT query for the uploaded RDF building graph. Use only supplied prefixes, entities, predicates, and relationships. Do not invent predicates or relationships. No explanation or Markdown. No SERVICE or update operations. Include LIMIT 100."},{"role":"user","content":f"Question: {question}\nPrefixes:\n{prefixes}\nTypes:\n{types}\nEntities:\n{entities}\nGraph triples:\n{triples}"}]}
 req=urllib.request.Request(endpoint,data=json.dumps(body).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
 try:
  with urllib.request.urlopen(req,timeout=45) as r: response=json.loads(r.read())["choices"][0]["message"]["content"].strip()
  start=re.search(r"(?i)\bSELECT\b",response)
  if not start:return None,"LLM did not return a SPARQL SELECT query."
  q=response[start.start():].strip()
  limit=re.search(r"(?i)\bLIMIT\s+\d+\b",q)
  if limit:q=q[:limit.end()]
  return q,None
 except Exception as e:return None,"LLM request failed: "+str(e)
def execute(g,q):
 q=q.strip()
 if not re.search(r"(?is)\bSELECT\b",q) or re.search(r"(?i)\b(INSERT|DELETE|LOAD|CLEAR|DROP|CREATE|MOVE|COPY|ADD|SERVICE)\b",q): raise ValueError("Only read-only SELECT queries are allowed; SERVICE and updates are blocked.")
 if "LIMIT" not in q.upper():q+="\nLIMIT 100"
 r=g.query(q); cols=[str(v) for v in r.vars]; rows=[]
 for row in r:
  rows.append({cols[i]:human(row[i]) if row[i] is not None else "" for i in range(len(cols))})
  if len(rows)>=100:break
 return cols,rows
@app.get("/")
def home(): return render_template("index.html")
@app.get("/api/status")
def status(): return jsonify({"loaded":LOADED,"dataset_name":NAME,"llm_enabled":bool(os.getenv("OPENAI_API_KEY")),"stats":stats(G) if LOADED else None})
@app.post("/api/upload")
def upload():
 global G,NAME,LOADED
 f=request.files.get("dataset")
 if not f or not f.filename:return jsonify(error="Choose a dataset file first."),400
 ext=os.path.splitext(f.filename)[1].lower(); fm={".ttl":"turtle",".turtle":"turtle",".rdf":"xml",".xml":"xml",".nt":"nt",".n3":"n3"}
 ambiguous_exts={"",".owl",".bin",".brick"}
 if ext not in fm and ext not in ambiguous_exts:return jsonify(error="Unsupported file extension. Use a Brick/RDF file (.ttl, .turtle, .brick, .bin, .owl, or no extension), or .rdf, .xml, .nt, .n3."),400
 import tempfile
 path=None
 try:
  with tempfile.NamedTemporaryFile(suffix=ext,delete=False) as t:path=t.name;f.save(path)
  formats=[fm[ext]] if ext in fm else ["xml","turtle","n3","nt"]
  new=None; parse_errors=[]
  for rdf_format in formats:
   candidate=Graph()
   try:candidate.parse(path,format=rdf_format)
   except Exception as e:
    parse_errors.append(str(e));continue
   if len(candidate):
    new=candidate;break
  if new is None:
   if parse_errors:raise ValueError("Could not parse file as a supported RDF format: "+parse_errors[-1])
   return jsonify(error="No RDF triples found in file."),400
  G=new;NAME=os.path.basename(f.filename);LOADED=True
  gr=groups(G)
  return jsonify(message="Dataset loaded successfully.",dataset_name=NAME,stats=stats(G),groups={k:len(v) for k,v in gr.items()},types=type_counts(G))
 except Exception as e:return jsonify(error="Could not parse dataset: "+str(e)),400
 finally:
  if path and os.path.exists(path):os.remove(path)
@app.post("/api/ask")
def ask():
 if not LOADED:return jsonify(error="Please upload a dataset first."),400
 q=str((request.get_json(silent=True) or {}).get("question","")).strip()
 if not q:return jsonify(error="Type a question."),400
 if len(q)>1000:return jsonify(error="Question is too long."),400
 st=stats(G); low=q.lower()
 if any(x in low for x in ("overview","summary","dataset information","how many triple","dataset size","dataset contain")):
  return jsonify(answer=f"Dataset {NAME} contains {st['triples']} RDF triples, {st['subjects']} distinct subjects, {st['predicates']} distinct predicates and {st['types']} observed RDF types.",rows=[],stats=st)
 gr=groups(G)
 wants_list=any(x in low for x in ("list","show","which","what","all","find","how many"))
 asks_sensors=any(x in low for x in ("sensor","sensors","temperature point","temperature sensor","humidity sensor","occupancy","thermostat","meter"))
 asks_rooms=any(x in low for x in ("room","rooms","hvac room","hvac rooms"))
 asks_zones=any(x in low for x in ("zone","zones","hvac zone","hvac zones"))
 asks_spaces=any(x in low for x in ("space","spaces","floor","floors"))
 if wants_list and asks_sensors:
  sensors=all_sensors(G)
  answer=f"Here are the first {len(sensors)} detected sensors. Classification is based on names and RDF types; verify the types for your model." if sensors else "No matching components found for sensors in the uploaded dataset."
  return jsonify(answer=answer,rows=sensors,stats=st)
 if wants_list and (asks_rooms or asks_zones or asks_spaces):
  terms=[]
  if asks_rooms: terms.append("room")
  if asks_zones: terms.append("zone")
  if asks_spaces: terms.extend(("space","floor"))
  spatial=matching_components(G,tuple(terms),("sensor","equipment","ahu","vav","fan","pump","boiler","chiller","meter","temperature","humidity","occupancy"))
  if asks_rooms and asks_zones:
   category="rooms and HVAC zones"
  elif asks_zones:
   category="HVAC zones"
  elif asks_rooms:
   category="rooms"
  else:
   category="spaces and floors"
  answer=f"Here are the first {len(spatial)} detected {category} from the uploaded dataset." if spatial else f"No {category} found in the uploaded dataset."
  return jsonify(answer=answer,rows=spatial,stats=st)
 for k,phrases in {"sensors":["sensor","temperature point","humidity"],"equipment":["equipment","ahu","vav","hvac","air handling","fan","pump"],"spaces":["building"]}.items():
  if wants_list and any(x in low for x in phrases):
   label="rooms and HVAC zones" if k=="spaces" else k
   return jsonify(answer=f"Here are the first {len(gr[k])} detected {label}. Classification is based on names and RDF types; verify the types for your model.",rows=gr[k],stats=st)
 if not os.getenv("OPENAI_API_KEY"):
  stop={"what","which","who","where","when","how","many","does","are","the","a","an","of","in","on","for","to","from","show","list","give","tell","me","about","all","data","dataset","building","information","please","can","you","have","has","and","with","related","available","this"}
  tokens=[x.strip(".,?:;").lower() for x in re.sub(r"[^A-Za-z0-9_ .:-]"," ",q).split() if x.lower() not in stop and len(x)>1]
  tokens.sort(key=len,reverse=True)
  term=""; rows=[]
  for token in tokens:
   candidates=[token]
   if token.endswith("ies") and len(token)>4:candidates.append(token[:-3]+"y")
   elif token.endswith("s") and len(token)>3 and not token.endswith(("ss","us")):candidates.append(token[:-1])
   for candidate in candidates:
    candidate_rows=matching_components(G,(candidate,)) if wants_list else search(G,candidate)
    if candidate_rows:
     term,rows=candidate,candidate_rows;break
   if term:break
  if not term and tokens:term=tokens[0]
  if wants_list and not rows:
   answer="No matching components found in the uploaded dataset."
  elif wants_list:
   answer=f"Found {len(rows)} matching components for “{term}” in the uploaded dataset."
  elif term:
   answer=f"Found {len(rows)} triples matching “{term}” in the uploaded graph." if rows else f"No triples matching “{term}” were found in the uploaded graph."
  else:
   answer="No searchable terms were found in the question."
  return jsonify(answer=answer,rows=rows,note="Using local component/triple search; configure OPENAI_API_KEY for generated SPARQL queries.",stats=st)
 sparql,note=llm_query(q,G)
 if sparql:
  try:
   cols,rows=execute(G,sparql)
   return jsonify(answer=f"Executed the LLM-generated query and returned {len(rows)} rows.",rows=rows,columns=cols,sparql=sparql,note="Results came from the uploaded graph.",stats=st)
  except Exception as e:
   return jsonify(error="Generated query could not run: "+str(e),note=note,stats=st),400
 return jsonify(error=note or "The LLM could not generate a valid SPARQL query.",stats=st),502
@app.post("/api/query")
def query():
 if not LOADED:return jsonify(error="Please upload a dataset first."),400
 try:
  cols,rows=execute(G,str((request.get_json(silent=True) or {}).get("sparql","")))
  return jsonify(answer=f"Query returned {len(rows)} rows.",columns=cols,rows=rows)
 except Exception as e:return jsonify(error=str(e)),400
if __name__=="__main__":app.run(host="127.0.0.1",port=int(os.getenv("PORT","5000")),debug=False)
