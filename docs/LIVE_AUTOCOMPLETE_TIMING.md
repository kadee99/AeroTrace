# Live browser autocomplete timing (Kareem, #10/#11)

This measures the professor's end-to-end keystroke-to-display requirement,
not the standalone Trie lookup time. It is a tool, not a performance result.

1. Start the real backend with the audited corpus, in a stable read-only
   snapshot. Do not add reports while measuring.
2. From frontend, run `npm ci` and `npm run build`, then
   `npm run preview -- --host 127.0.0.1 --port 4173 --strictPort`.
   The preview proxies API calls to the local backend on port 8000.
3. From another frontend terminal, with Google Chrome installed:

```powershell
$sha = git rev-parse HEAD
npm run benchmark:autocomplete -- --commit $sha --prefix run --prefix eng --prefix appro --prefix weath --prefix land --passes 20 --output ../data/final/autocomplete-browser.json
```

Select representative prefixes that have actual completions in the corpus;
record the selection, including short and common prefixes. The tool types
the final character via Playwright and measures inside the page from the
trusted input event through visible matching options and two animation
frames. It includes the application's debounce, HTTP, React and rendering,
not the preceding characters. It requires the dropdown to clear between
queries, compares actual visible suggestions with the real endpoint,
records counts and checks corpus statistics before and after. No API mocks.

The strict target is all observed samples below 100 ms. The two-frame
confirmation makes this a conservative rendering proxy, not a hardware
display measurement. Report first, median, nearest-rank p95 and maximum;
headless Chrome, local host, cache state and display refresh may affect
timings. First does not mean cold. Record the actual audited index generation
and hardware separately. Confirm 3–5 suggestions where sufficient prefix
matches exist; comparing with the API is not an independent Trie oracle.
Keep evidence local and distinguish controlled-fixture and full-corpus runs.
A syntax check in the build is not execution or performance evidence.
