# Building Data Assistant Portal

## Run on Windows
1. Extract the ZIP and open this folder in VS Code.
2. In Terminal, run:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python app.py
   ```
3. Open http://127.0.0.1:5000 in Chrome.
4. Upload `sample_building.ttl` first to test the portal. Then try an existing Brick `.ttl` model.

## Features
- Upload Brick/RDF files named `.ttl`, `.turtle`, `.brick`, `.bin`, `.owl`, or without an extension, plus `.rdf`, `.xml`, `.nt`, and `.n3` files (max 20 MB). Known extensions select their RDF syntax; `.brick`, `.bin`, `.owl`, and extensionless files are parsed by trying supported RDF syntaxes.
- Shows RDF statistics and approximate groups for sensors, equipment and spaces.
- Answers basic dataset overview/category questions and uses an OpenAI-compatible API for natural-language SPARQL generation.
- Runs read-only SPARQL SELECT queries.

## LLM API connection
Set the API key in the terminal before running the app. Never add keys to frontend JavaScript or commit them to GitHub:
```powershell
$env:OPENAI_API_KEY="your_api_key_here"
$env:OPENAI_MODEL="gpt-4o-mini"
python app.py
```
For a compatible provider, optionally set `OPENAI_BASE_URL` to its chat completions endpoint. API access may cost money. Without `OPENAI_API_KEY`, built-in category lookups and local keyword searches remain available; generated SPARQL queries require the key.

## Dataset links
- Brick resources: https://brickschema.org/resources/
- Brick examples: https://github.com/BrickSchema/Brick/tree/master/examples
- Brick Example Server: https://github.com/BrickSchema/brick-example-server

## Important limitations
This is a local single-user student prototype. One graph is kept in process memory while the app runs. It is not ready for public deployment; production needs authentication, per-user dataset isolation, query timeouts, stronger query validation, and other security controls. The entity classifier is heuristic. A Brick model may contain metadata and relationships but not actual time-series sensor readings.
