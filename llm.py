import json
from typing import Dict, Any, List, Optional, Callable
import config
from tools import (
    registry_lookup, 
    vulnerability_check, 
    github_activity, 
    web_discussion_search, 
    github_code_search
)

# Tool mapping to functions
TOOL_MAPPING = {
    "registry_lookup": registry_lookup,
    "vulnerability_check": vulnerability_check,
    "github_activity": github_activity,
    "web_discussion_search": web_discussion_search,
    "github_code_search": github_code_search,
}

def register_tool(name: str, func: Callable):
    TOOL_MAPPING[name] = func

# Tool Schemas for OpenAI and Anthropic
# The 5 schemas are declared here. Since Milestone 1 only runs registry_lookup and vulnerability_check,
# we include them, and will dynamically register others as they are implemented.
TOOLS_SCHEMA = [
    {
        "name": "registry_lookup",
        "description": "Look up package info in npm or PyPI registry. Returns latest version, publish dates, license, downloads, direct dependencies, and repository URLs.",
        "parameters": {
            "type": "object",
            "properties": {
                "ecosystem": {
                    "type": "string",
                    "enum": ["npm", "pypi"],
                    "description": "The package ecosystem ('npm' or 'pypi')."
                },
                "package_name": {
                    "type": "string",
                    "description": "The name of the package."
                }
            },
            "required": ["ecosystem", "package_name"]
        }
    },
    {
        "name": "vulnerability_check",
        "description": "Check the OSV.dev database for known vulnerabilities for a specific package version.",
        "parameters": {
            "type": "object",
            "properties": {
                "ecosystem": {
                    "type": "string",
                    "enum": ["npm", "pypi"],
                    "description": "The package ecosystem ('npm' or 'pypi')."
                },
                "package_name": {
                    "type": "string",
                    "description": "The name of the package."
                },
                "version": {
                    "type": "string",
                    "description": "The specific version of the package (e.g., '1.0.0')."
                }
            },
            "required": ["ecosystem", "package_name", "version"]
        }
    },
    {
        "name": "github_activity",
        "description": "Retrieve repository metadata, stars, forks, open issues count, oldest unanswered issue (maintenance signal), and recent commit frequency from GitHub.",
        "parameters": {
            "type": "object",
            "properties": {
                "owner": {
                    "type": "string",
                    "description": "The GitHub owner/organization name."
                },
                "repo": {
                    "type": "string",
                    "description": "The GitHub repository name."
                }
            },
            "required": ["owner", "repo"]
        }
    },
    {
        "name": "web_discussion_search",
        "description": "Search the web for package comparisons, deprecated notices, security issues, migration guides, and developer community sentiment.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "github_code_search",
        "description": "Query GitHub Code Search to find real-world code usage examples of the package in public repositories.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The code search query (e.g., 'import lodash')."
                }
            },
            "required": ["query"]
        }
    }
]

def get_schemas_for_active_tools():
    # Only return schemas for tools that are currently registered in TOOL_MAPPING
    return [t for t in TOOLS_SCHEMA if t["name"] in TOOL_MAPPING]

class GeminiLLM:
    def __init__(self, api_key: str, system_prompt: str):
        from google import genai
        self.client = genai.Client(api_key=api_key)
        self.model = "gemini-2.5-flash"
        self.system_prompt = system_prompt
        
    def chat(self, user_message: str, console_logger=None) -> str:
        from google.genai import types
        
        # Build the tools list using registered functions
        # For Gemini, we can pass standard python functions.
        # But wait! If we register a tool dynamically, it's already in TOOL_MAPPING.
        # We can pass the actual functions from TOOL_MAPPING.
        active_funcs = list(TOOL_MAPPING.values())
        
        chat = self.client.chats.create(
            model=self.model,
            config=types.GenerateContentConfig(
                system_instruction=self.system_prompt,
                tools=active_funcs,
                temperature=0.2,
                max_output_tokens=8192
            )
        )
        
        response = chat.send_message(user_message)
        turns = 0
        max_turns = 15
        
        while turns < max_turns:
            if not response.function_calls:
                return response.text or ""
                
            function_responses = []
            for call in response.function_calls:
                name = call.name
                args = call.args
                
                if console_logger:
                    console_logger(name, args, stage="start")
                    
                func = TOOL_MAPPING.get(name)
                if func:
                    try:
                        result = func(**args)
                    except Exception as e:
                        result = json.dumps({"error": f"Error running {name}: {str(e)}. Do not retry this tool call; proceed to write your verdict report using other available data or state the error."})
                else:
                    result = json.dumps({"error": f"Tool {name} not found"})
                    
                if console_logger:
                    console_logger(name, args, stage="complete", result=result)
                    
                function_responses.append(
                    types.Part.from_function_response(
                        name=name,
                        response={"result": result}
                    )
                )
                
            turns += 1
            response = chat.send_message(function_responses)
            
        return "Error: Maximum agent turns exceeded."

class OpenAILLM:
    def __init__(self, api_key: str, system_prompt: str):
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key)
        self.model = "gpt-4o-mini"
        self.system_prompt = system_prompt
        
    def chat(self, user_message: str, console_logger=None) -> str:
        active_schemas = get_schemas_for_active_tools()
        tools = [{"type": "function", "function": t} for t in active_schemas]
        
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_message}
        ]
        
        turns = 0
        max_turns = 15
        
        while turns < max_turns:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools if tools else None,
                temperature=0.2
            )
            
            assistant_msg = response.choices[0].message
            msg_dict = {
                "role": "assistant",
                "content": assistant_msg.content
            }
            
            if assistant_msg.tool_calls:
                msg_dict["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments
                        }
                    } for tc in assistant_msg.tool_calls
                ]
                
            messages.append(msg_dict)
            
            if not assistant_msg.tool_calls:
                return assistant_msg.content or ""
                
            for tc in assistant_msg.tool_calls:
                name = tc.function.name
                raw_args = tc.function.arguments
                try:
                    args = json.loads(raw_args)
                except Exception:
                    args = {}
                    
                if console_logger:
                    console_logger(name, args, stage="start")
                    
                func = TOOL_MAPPING.get(name)
                if func:
                    try:
                        result = func(**args)
                    except Exception as e:
                        result = json.dumps({"error": f"Error running {name}: {str(e)}. Do not retry this tool call; proceed to write your verdict report using other available data or state the error."})
                else:
                    result = json.dumps({"error": f"Tool {name} not found"})
                    
                if console_logger:
                    console_logger(name, args, stage="complete", result=result)
                    
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": name,
                    "content": result
                })
                
            turns += 1
            
        return "Error: Maximum agent turns exceeded."

class AnthropicLLM:
    def __init__(self, api_key: str, system_prompt: str):
        from anthropic import Anthropic
        self.client = Anthropic(api_key=api_key)
        self.model = "claude-3-5-sonnet-20241022"
        self.system_prompt = system_prompt
        
    def chat(self, user_message: str, console_logger=None) -> str:
        active_schemas = get_schemas_for_active_tools()
        tools = []
        for t in active_schemas:
            tools.append({
                "name": t["name"],
                "description": t["description"],
                "input_schema": t["parameters"]
            })
            
        messages = [
            {"role": "user", "content": user_message}
        ]
        
        turns = 0
        max_turns = 15
        
        while turns < max_turns:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=4000,
                system=self.system_prompt,
                messages=messages,
                tools=tools if tools else None,
                temperature=0.2
            )
            
            assistant_content = []
            tool_calls = []
            
            for block in response.content:
                if block.type == "text":
                    assistant_content.append({
                        "type": "text",
                        "text": block.text
                    })
                elif block.type == "tool_use":
                    tool_calls.append(block)
                    assistant_content.append({
                        "type": "tool_use",
                        "id": block.id,
                        "name": block.name,
                        "input": block.input
                    })
                    
            messages.append({
                "role": "assistant",
                "content": assistant_content
            })
            
            if not tool_calls:
                text_pieces = [b.text for b in response.content if b.type == "text"]
                return "\n".join(text_pieces)
                
            tool_results = []
            for tc in tool_calls:
                name = tc.name
                args = tc.input
                
                if console_logger:
                    console_logger(name, args, stage="start")
                    
                func = TOOL_MAPPING.get(name)
                if func:
                    try:
                        result = func(**args)
                    except Exception as e:
                        result = json.dumps({"error": f"Error running {name}: {str(e)}. Do not retry this tool call; proceed to write your verdict report using other available data or state the error."})
                else:
                    result = json.dumps({"error": f"Tool {name} not found"})
                    
                if console_logger:
                    console_logger(name, args, stage="complete", result=result)
                    
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tc.id,
                    "content": result
                })
                
            messages.append({
                "role": "user",
                "content": tool_results
            })
            
            turns += 1
            
        return "Error: Maximum agent turns exceeded."

class MockLLM:
    def __init__(self, api_key: str, system_prompt: str):
        self.system_prompt = system_prompt
        
    def chat(self, user_message: str, console_logger=None) -> str:
        # Simulate registry lookup and github activity tool triggers
        import time
        
        # If compare mode
        if "compare" in user_message.lower():
            if console_logger:
                console_logger("registry_lookup", {"package_name": "moment", "ecosystem": "npm"}, stage="start")
                time.sleep(0.5)
                # Mock result for telemetry
                r1 = json.dumps({
                    "package_name": "moment", "ecosystem": "npm", "latest_version": "2.30.1", "license": "MIT", "downloads_last_month": 140000000,
                    "github_repo": {"owner": "moment", "repo": "moment"}, "direct_dependencies_count": 0, "vulnerability_info": {"vulnerability_count": 0}
                })
                console_logger("registry_lookup", {"package_name": "moment", "ecosystem": "npm"}, stage="complete", result=r1)
                
                console_logger("github_activity", {"owner": "moment", "repo": "moment"}, stage="start")
                time.sleep(0.5)
                g1 = json.dumps({
                    "owner": "moment", "repo": "moment", "stars": 47000, "forks": 7000, "open_issues_count": 300,
                    "recent_commits_last_90_days": 0, "oldest_open_issue": {"age_days": 4000}, "last_commit_date": "2023-09-01T00:00:00Z"
                })
                console_logger("github_activity", {"owner": "moment", "repo": "moment"}, stage="complete", result=g1)
                
                console_logger("registry_lookup", {"package_name": "date-fns", "ecosystem": "npm"}, stage="start")
                time.sleep(0.5)
                r2 = json.dumps({
                    "package_name": "date-fns", "ecosystem": "npm", "latest_version": "3.6.0", "license": "MIT", "downloads_last_month": 60000000,
                    "github_repo": {"owner": "date-fns", "repo": "date-fns"}, "direct_dependencies_count": 1, "vulnerability_info": {"vulnerability_count": 0}
                })
                console_logger("registry_lookup", {"package_name": "date-fns", "ecosystem": "npm"}, stage="complete", result=r2)
                
                console_logger("github_activity", {"owner": "date-fns", "repo": "date-fns"}, stage="start")
                time.sleep(0.5)
                g2 = json.dumps({
                    "owner": "date-fns", "repo": "date-fns", "stars": 33000, "forks": 1500, "open_issues_count": 120,
                    "recent_commits_last_90_days": 85, "oldest_open_issue": {"age_days": 180}, "last_commit_date": "2026-06-15T00:00:00Z"
                })
                console_logger("github_activity", {"owner": "date-fns", "repo": "date-fns"}, stage="complete", result=g2)
                
                console_logger("web_discussion_search", {"query": "moment vs date-fns"}, stage="start")
                time.sleep(0.5)
                console_logger("web_discussion_search", {"query": "moment vs date-fns"}, stage="complete", result="{}")
                
            return """
### Verdict: Avoid (moment) / Safe default (date-fns)

1. **VERDICT**: Avoid `moment` and choose `date-fns` instead.
2. **WHY**: Moment.js is deprecated and completely unmaintained (0 commits in 90 days). In contrast, `date-fns` is highly active (85 commits in 90 days), modular, and has a significantly smaller bundle footprint.
3. **WATCH FOR**: Avoid bundle bloat with moment. Watch for minor API differences when migrating to date-fns.
4. **ALTERNATIVES**: Day.js (if you require a moment-compatible API), Luxon (if you prefer object-oriented date objects).
"""
        else:
            pkg = "moment"
            if "pypi" in user_message.lower() or "requests" in user_message.lower():
                pkg = "requests"
                
            if pkg == "moment":
                if console_logger:
                    console_logger("registry_lookup", {"package_name": "moment", "ecosystem": "npm"}, stage="start")
                    time.sleep(0.5)
                    r1 = json.dumps({
                        "package_name": "moment", "ecosystem": "npm", "latest_version": "2.30.1", "license": "MIT", "downloads_last_month": 140000000,
                        "github_repo": {"owner": "moment", "repo": "moment"}, "direct_dependencies_count": 0, "vulnerability_info": {"vulnerability_count": 0}
                    })
                    console_logger("registry_lookup", {"package_name": "moment", "ecosystem": "npm"}, stage="complete", result=r1)
                    
                    console_logger("github_activity", {"owner": "moment", "repo": "moment"}, stage="start")
                    time.sleep(0.5)
                    g1 = json.dumps({
                        "owner": "moment", "repo": "moment", "stars": 47000, "forks": 7000, "open_issues_count": 300,
                        "recent_commits_last_90_days": 0, "oldest_open_issue": {"age_days": 4000}, "last_commit_date": "2023-09-01T00:00:00Z"
                    })
                    console_logger("github_activity", {"owner": "moment", "repo": "moment"}, stage="complete", result=g1)
                    
                return """
### Verdict: Avoid

1. **VERDICT**: Avoid
2. **WHY**: Moment.js is deprecated by its maintainers and is effectively unmaintained (0 commits in 90 days). It introduces significant bundle size overhead.
3. **WATCH FOR**: Lack of active maintenance, deprecated upstream status.
4. **ALTERNATIVES**: date-fns (modular design), Day.js (lightweight drop-in alternative).
"""
            else:
                if console_logger:
                    console_logger("registry_lookup", {"package_name": "requests", "ecosystem": "pypi"}, stage="start")
                    time.sleep(0.5)
                    r1 = json.dumps({
                        "package_name": "requests", "ecosystem": "PyPI", "latest_version": "2.32.3", "license": "Apache-2.0", "downloads_last_month": "Unknown",
                        "github_repo": {"owner": "psf", "repo": "requests"}, "direct_dependencies_count": 4, "vulnerability_info": {"vulnerability_count": 0}
                    })
                    console_logger("registry_lookup", {"package_name": "requests", "ecosystem": "PyPI"}, stage="complete", result=r1)
                    
                    console_logger("github_activity", {"owner": "psf", "repo": "requests"}, stage="start")
                    time.sleep(0.5)
                    g1 = json.dumps({
                        "owner": "psf", "repo": "requests", "stars": 51000, "forks": 9000, "open_issues_count": 220,
                        "recent_commits_last_90_days": 18, "oldest_open_issue": {"age_days": 500}, "last_commit_date": "2026-06-10T00:00:00Z"
                    })
                    console_logger("github_activity", {"owner": "psf", "repo": "requests"}, stage="complete", result=g1)
                    
                return """
### Verdict: Safe default

1. **VERDICT**: Safe default
2. **WHY**: Requests is the industry standard HTTP client for Python. It is backed by the Python Software Foundation, highly mature, and actively maintained.
3. **WATCH FOR**: Synchronous blocking behavior (not suitable for async loops).
4. **ALTERNATIVES**: HTTPX (async support), urllib3 (underlying connection manager).
"""

def get_llm_client(system_prompt: str, provider: Optional[str] = None) -> Any:
    if not provider:
        provider = config.get_default_provider()
        
    if not provider:
        raise ValueError(
            "No LLM provider configured. Please set GEMINI_API_KEY, ANTHROPIC_API_KEY, or OPENAI_API_KEY in your .env file."
        )
        
    p = provider.lower().strip()
    if p == "mock":
        return MockLLM("mock-api-key", system_prompt)
    elif p == "gemini":
        if not config.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is not configured.")
        return GeminiLLM(config.GEMINI_API_KEY, system_prompt)
    elif p == "anthropic" or p == "claude":
        if not config.ANTHROPIC_API_KEY:
            raise ValueError("ANTHROPIC_API_KEY is not configured.")
        return AnthropicLLM(config.ANTHROPIC_API_KEY, system_prompt)
    elif p == "openai":
        if not config.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY is not configured.")
        return OpenAILLM(config.OPENAI_API_KEY, system_prompt)
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")
