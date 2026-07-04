# Tasks: Dependency Detective

- [x] **Milestone 1 — Core loop works end to end**
  - [x] Initialize Python project and create virtualenv/dependencies (`requirements.txt`, `.env.example`, `config.py`)
  - [x] Implement `registry_lookup` and `vulnerability_check` in `tools.py`
  - [x] Implement LLM interface client wrappers (`llm.py` supporting Gemini, Anthropic, OpenAI)
  - [x] Build the core tool-calling agent loop skeleton (`agent.py`)
  - [x] Create basic CLI command execution (`detective.py`) and verify end-to-end flow
- [x] **Milestone 2 — Add maintenance signals**
  - [x] Implement `github_activity` tool in `tools.py`
  - [x] Expose `github_activity` tool to the agent loop
  - [x] Verify maintenance signals correctly affect verdict on test packages (like `moment`)
- [x] **Milestone 3 — Add community context and refine synthesis**
  - [x] Implement `web_discussion_search` using Tavily (with free DuckDuckGo search fallback)
  - [x] Expose search to the agent loop
  - [x] Refine the senior engineer verdict synthesis prompt
  - [x] Validate against standard package test set (e.g. `lodash`, `left-pad`, `request`, `requests`)
- [x] **Milestone 4 — Advanced features**
  - [x] Implement package comparison mode (two packages parsed and analyzed side by side)
  - [x] Implement `github_code_search` tool (to find real-world code snippets demonstrating package usage)
- [x] **Milestone 5 — Polish, documentation, and error handling**
  - [x] Enhance CLI styling and console layout with `rich`
  - [x] Gracefully handle registry search misses, rate limits, and LLM API errors
  - [x] Add `README.md` and complete walkthrough documentation

## GitHub Action Wrapper Milestones

- [x] **Milestone 1: Standalone Diff Detection**
  - [x] Create `diff_parser.py` supporting `package.json`, `requirements.txt`, and `pyproject.toml`
  - [x] Write and verify a local test script to run it against a public PR diff
- [x] **Milestone 2: Standalone Comment Formatting**
  - [x] Create `comment_formatter.py` to compile multiple verdicts into a single collapsible markdown comment
  - [x] Test formatting with dummy data to verify markdown structures
- [x] **Milestone 3: entrypoint.py Full Local Integration**
  - [x] Create `entrypoint.py` orchestrating context parsing, diff checking, and agent invocations
  - [x] Test running `entrypoint.py` locally and printing the final PR comment to stdout
- [x] **Milestone 4: Comment Posting & Updating**
  - [x] Integrate GitHub REST API comment query/post/patch logic into `entrypoint.py`
  - [x] Verify posting and updating on a test PR
- [x] **Milestone 5: Action Containerization**
  - [x] Write `Dockerfile` and `action.yml`
  - [x] Build the Docker container locally and verify dependencies
- [x] **Milestone 6: Documentation & Installation Guides**
  - [x] Update `README.md` with configuration setup and example workflow YAML
