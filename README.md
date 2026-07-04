# 🕵️ Dependency Detective

![Dependency Detective Banner](dependency_detective_banner.png)


Dependency Detective is a command-line developer agent that takes a software package name (npm or PyPI) and produces a single synthesized senior-engineer verdict report on whether you should depend on it.

Instead of manually checking package registries, GitHub repo metrics, vulnerability databases, and community discussions, Dependency Detective runs a tool-calling LLM loop to retrieve raw data and write a plain-English judgment call—just like a senior engineer would answer "should I use this?" in a Slack message.

## Features

- **Dynamic Tool-Calling Loop**: Uses LLMs to decide which tools to call dynamically (rather than running a rigid sequence).
- **Multi-Provider Support**: Works out of the box with Gemini, Claude, or OpenAI.
- **5 Integrated Detective Tools**:
  1. Registry metadata (npm & PyPI)
  2. Vulnerability queries (OSV.dev)
  3. GitHub maintenance metrics (Stars, forks, last commit date, recent commit frequency, and age of oldest open unanswered issue)
  4. Web discussion search (Tavily, with zero-config DuckDuckGo fallback)
  5. GitHub code search (to see real-world usage snippets)
- **Comparison Mode**: Compare two packages side-by-side (e.g., `moment` vs `date-fns`).
- **Autodetects Ecosystem**: Autodetects whether a package belongs to npm or PyPI by querying both registries.
- **Rich Terminal UI**: Displays real-time spinners and logs of agent reasoning, rendering the final verdict in clean terminal markdown.

---

## Installation

1. **Clone or copy the files** to your project directory.
2. **Install the dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

---

## Setup & Configuration

Create a `.env` file in the root directory and add your API keys:

```env
# LLM API Keys (At least one of these is required)
GEMINI_API_KEY=your_gemini_api_key_here
ANTHROPIC_API_KEY=your_anthropic_api_key_here
OPENAI_API_KEY=your_openai_api_key_here

# GitHub Token (Optional but recommended to avoid rate limits and search code)
GITHUB_TOKEN=your_github_token_here

# Web Search API Key (Optional, falls back to DuckDuckGo search if omitted)
TAVILY_API_KEY=your_tavily_api_key_here
```

*Note: If no LLM provider is explicitly passed in the command line, Dependency Detective will automatically select a provider in order of key availability: Gemini -> Anthropic -> OpenAI.*

---

## Usage

### 1. Single Package Lookup
To analyze a package, simply run the script with the package name:
```bash
python detective.py moment
```
```bash
python detective.py requests
```

### 2. Comparison Mode
To compare two packages side-by-side, pass both package names:
```bash
python detective.py moment date-fns
```

### 3. Specify Ecosystem
By default, the ecosystem is autodetected. You can override it using `--ecosystem`:
```bash
python detective.py requests --ecosystem pypi
```

### 4. Choose LLM Provider
To force a specific LLM client, use `--provider` or `-p` (`gemini`, `anthropic`, `openai`, or `mock`):
```bash
python detective.py lodash --provider gemini
```

### 5. Mock / Offline Mode
To run the CLI offline or demo the tool telemetry tables and agent verdict layouts without configuring active API keys, use the `mock` provider:
```bash
python detective.py moment --provider mock
python detective.py moment date-fns --provider mock
```

---

## How It Works

Dependency Detective executes a tool-calling loop:
1. **Initialize**: Starts with the senior-engineer system prompt and the user package query.
2. **Reasoning**: The LLM determines what it needs (e.g., "I need to check the registry for `left-pad` first to see its GitHub repo").
3. **Execution**: The script executes the tool and returns the JSON result to the LLM.
4. **Iterate**: The LLM examines the data and calls another tool if necessary (e.g., "Now I will check if `left-pad` has CVEs").
5. **Synthesis**: Once the LLM has sufficient data, it writes a markdown report covering:
   - **VERDICT**: One-line recommendation (Safe default / Fine with caveats / Risky / Avoid).
   - **WHY**: Brief paragraph explaining the core rationale.
   - **WATCH FOR**: Red/yellow flags.
   - **ALTERNATIVES**: Suggested alternatives with selective use cases.
   - **IF MIGRATING**: Relevant API surface differences if deprecating/migrating.

---

## GitHub Action Integration

Dependency Detective can be run automatically as a **GitHub Action** on pull requests to analyze newly added dependencies. It will diff the PR branch files (`package.json`, `requirements.txt`, or `pyproject.toml`) against the base branch, scan only the newly introduced packages, and post a batched collapsible markdown audit report as a comment on the PR. 

Subsequent pushes to the same PR will update the existing bot comment instead of creating new ones.

### Action Inputs

| Input | Description | Required | Default |
| :--- | :--- | :--- | :--- |
| `github-token` | GITHUB_TOKEN to write comments. | Yes | `${{ github.token }}` |
| `llm-provider` | The LLM provider (`gemini`, `openai`, `anthropic`). | No | `gemini` |
| `gemini-api-key` | Google Gemini API key. | No | |
| `openai-api-key` | OpenAI API key. | No | |
| `anthropic-api-key` | Anthropic Claude API key. | No | |
| `fail-on-risk` | Fail the Action run (exit code 1) if any package is found to have a verdict of 'Risky' or 'Avoid'. | No | `false` |

### Example Workflow YAML

Add this workflow to your repository under `.github/workflows/dependency-detective.yml`:

```yaml
name: Dependency Auditor

on:
  pull_request:
    types: [opened, synchronize]
    paths:
      - '**/package.json'
      - '**/requirements.txt'
      - '**/pyproject.toml'

jobs:
  audit-dependencies:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout Code
        uses: actions/checkout@v4

      - name: Run Dependency Detective
        uses: ./  # Points to the root Action definition in your custom repo
        with:
          github-token: ${{ secrets.GITHUB_TOKEN }}
          llm-provider: "gemini" # Or "openai" / "anthropic"
          gemini-api-key: ${{ secrets.GEMINI_API_KEY }}
          fail-on-risk: "true" # Optional: block PR merge if security violations occur
```

### Monorepo Support
- **Monorepos**: Fully supported! The Action automatically detects and scans dependency manifest changes (`package.json`, `requirements.txt`, `pyproject.toml`) located anywhere in your repository subdirectories, batching them into a single comprehensive PR comment report.

