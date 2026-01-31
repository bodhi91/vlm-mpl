# Claude Interface

## Overview

The `ClaudeInterface` provides a robust wrapper around the Claude CLI for invoking the AI model with various context types. It handles authentication, timeouts, retries, and fallback modes.

**Source File**: `core/claude_interface.py`

---

## Key Features

1. **CLI Verification** - Checks Claude CLI availability and authentication
2. **Timeout Handling** - Configurable timeouts with retry logic
3. **Vision Support** - Image analysis capabilities
4. **Dry Run Mode** - Simulated responses for testing
5. **Context Management** - File and directory context injection

---

## Initialization

```python
class ClaudeInterface:
    def __init__(
        self,
        working_dir: Path,
        timeout: int = 600,        # 10 minutes default
        model: str = None,         # Use default model
        dry_run: bool = False      # Real calls by default
    ):
        self.working_dir = Path(working_dir)
        self.timeout = timeout
        self.model = model
        self.dry_run = dry_run
        self.cli_available = False
        
        self._verify_claude_cli()
```

---

## CLI Verification

On initialization, the interface verifies Claude CLI is available and authenticated:

```python
def _verify_claude_cli(self):
    """Verify that Claude CLI is installed and accessible."""
    
    # Remove ANTHROPIC_API_KEY to use OAuth credentials
    env = os.environ.copy()
    env.pop('ANTHROPIC_API_KEY', None)
    
    try:
        # Check version
        result = subprocess.run(
            ["claude", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            env=env
        )
        
        if result.returncode == 0:
            logger.info(f"Claude CLI available: {result.stdout.strip()}")
            self.cli_available = True
            
            # Test authentication
            test_result = subprocess.run(
                ["claude", "--print", "--dangerously-skip-permissions", "Say OK"],
                capture_output=True,
                text=True,
                timeout=30,
                env=env
            )
            
            if test_result.returncode != 0:
                if "credentials" in test_result.stderr.lower():
                    logger.warning("Claude CLI not authenticated. Running in dry-run mode.")
                    self.dry_run = True
                    
    except FileNotFoundError:
        logger.warning("Claude CLI not found. Running in dry-run mode.")
        self.dry_run = True
```

---

## Primary Invocation Method

### `invoke()`

The main method for sending prompts to Claude:

```python
def invoke(
    self,
    prompt: str,
    add_files: Optional[List[str]] = None,
    add_dirs: Optional[List[str]] = None,
    output_format: str = "text",
    system_prompt: Optional[str] = None
) -> str:
    """
    Invoke Claude CLI with the given prompt and context.
    
    Args:
        prompt: The prompt to send to Claude
        add_files: List of file paths to add as context
        add_dirs: List of directory paths to add as context
        output_format: Output format (text, json, stream-json)
        system_prompt: Optional system prompt
    
    Returns:
        Claude's response as a string
    """
```

### Implementation Details

```python
def invoke(self, prompt, add_files=None, ...):
    # Handle dry-run mode
    if self.dry_run:
        return self._generate_dry_run_response(prompt)
    
    # Build full prompt with file contents embedded
    full_prompt_parts = []
    
    for file_path in (add_files or []):
        fp = Path(file_path)
        if fp.exists():
            if fp.suffix.lower() in ['.png', '.jpg', '.jpeg', '.gif', '.webp']:
                # For images, include path for Claude to read
                full_prompt_parts.append(f"Please analyze the image at: {fp.absolute()}")
            else:
                # For text files, embed content
                with open(fp, 'r') as f:
                    content = f.read()
                if len(content) > 50000:
                    content = content[:50000] + "\n... (truncated)"
                full_prompt_parts.append(f"File: {file_path}\n```\n{content}\n```")
    
    full_prompt_parts.append(prompt)
    full_prompt = "\n\n".join(full_prompt_parts)
    
    # Build command
    cmd = ["claude", "--print", "--output-format", output_format, 
           "--dangerously-skip-permissions"]
    
    if system_prompt:
        cmd.extend(["--system-prompt", system_prompt])
    
    if self.model:
        cmd.extend(["--model", self.model])
```

---

## Retry Logic

The interface includes exponential backoff for transient failures:

```python
max_retries = 3

for attempt in range(max_retries):
    try:
        start_time = time.time()
        
        result = subprocess.run(
            cmd,
            cwd=self.working_dir,
            input=full_prompt,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            env=env
        )
        
        elapsed = time.time() - start_time
        logger.info(f"Claude CLI completed in {elapsed:.1f}s")
        
        if result.returncode != 0:
            # Check for retryable errors (crashes)
            if result.returncode in [-6, -9, -11, -15]:  # SIGABRT, SIGKILL, SIGSEGV, SIGTERM
                if attempt < max_retries - 1:
                    wait_time = (attempt + 1) * 5  # 5s, 10s, 15s
                    logger.warning(f"Claude CLI crashed, retrying in {wait_time}s...")
                    time.sleep(wait_time)
                    continue
            
            raise RuntimeError(f"Claude CLI failed: {error_msg}")
        
        return result.stdout
        
    except subprocess.TimeoutExpired:
        if attempt < max_retries - 1:
            wait_time = (attempt + 1) * 5
            logger.warning(f"Claude CLI timed out, retrying in {wait_time}s...")
            time.sleep(wait_time)
            continue
        
        raise RuntimeError(f"Claude CLI timed out after {self.timeout} seconds")
```

---

## Vision Support

### `invoke_with_image()`

For visual analysis:

```python
def invoke_with_image(
    self,
    prompt: str,
    image_path: str,
    add_files: Optional[List[str]] = None,
    system_prompt: Optional[str] = None
) -> str:
    """
    Invoke Claude with an image for visual analysis.
    
    Args:
        prompt: The prompt to send to Claude
        image_path: Path to the image file
        add_files: Additional files to add as context
        system_prompt: Optional system prompt
    
    Returns:
        Claude's response as a string
    """
    if not Path(image_path).exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    
    # Build file list with image first
    files = [str(image_path)]
    if add_files:
        files.extend(add_files)
    
    return self.invoke(
        prompt=prompt,
        add_files=files,
        system_prompt=system_prompt
    )
```

---

## JSON Output

### `invoke_with_json_output()`

For structured responses:

```python
def invoke_with_json_output(
    self,
    prompt: str,
    add_files: Optional[List[str]] = None,
    add_dirs: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Invoke Claude and parse JSON from the response.
    """
    # Add instruction to output JSON
    json_prompt = f"""{prompt}

Output your response as valid JSON only, with no additional text or markdown formatting."""
    
    response = self.invoke(prompt=json_prompt, add_files=add_files)
    
    try:
        return json.loads(response)
    except json.JSONDecodeError:
        # Try to find JSON block in response
        json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(1))
        
        # Try to find any JSON object
        json_match = re.search(r'\{.*\}', response, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(0))
        
        raise ValueError("Could not parse JSON from Claude response")
```

---

## Dry Run Mode

For testing without Claude CLI:

```python
def _generate_dry_run_response(self, prompt: str) -> str:
    """Generate a simulated response for dry-run mode."""
    
    if "DECISION" in prompt:
        return "Based on analysis, the placement appears acceptable.\n\nDECISION: acceptable"
    elif "json" in prompt.lower():
        return '{"status": "dry_run", "message": "Simulated response"}'
    else:
        return "Dry-run mode: Simulated response. Claude CLI is not available."
```

---

## Configuration

### Timeout Configuration

Default: 1800 seconds (30 minutes) in `config/default_config.yaml`:

```yaml
claude:
  timeout: 1800
  output_format: "text"
  model: null  # Use default model
```

### Why 30 Minutes?

Large prompts (with design files) can take significant time to process. The timeout accounts for:
- File context processing
- Complex reasoning for placement
- Vision analysis of images
- Network latency

---

## Logging

The interface logs key metrics:

```python
prompt_size_kb = len(full_prompt) / 1024
logger.info(f"Claude CLI call starting (prompt: {prompt_size_kb:.1f}KB, timeout: {self.timeout}s)...")

# After completion
elapsed = time.time() - start_time
response_size_kb = len(result.stdout or '') / 1024
logger.info(f"Claude CLI completed in {elapsed:.1f}s (response: {response_size_kb:.1f}KB)")
```

---

## Environment Handling

The interface removes `ANTHROPIC_API_KEY` to use OAuth credentials:

```python
env = os.environ.copy()
env.pop('ANTHROPIC_API_KEY', None)  # Use OAuth credentials instead
```

This ensures consistent authentication behavior when the Claude CLI is authenticated via OAuth.

---

## Template Support

```python
def create_prompt_from_template(self, template: str, **kwargs) -> str:
    """
    Create a prompt by filling in a template.
    
    Args:
        template: Template string with {placeholders}
        **kwargs: Values to fill in
    
    Returns:
        Filled template string
    """
    return template.format(**kwargs)
```

---

## Usage Example

```python
from core.claude_interface import ClaudeInterface

# Initialize
claude = ClaudeInterface(
    working_dir=Path("./output"),
    timeout=1800,
    dry_run=False
)

# Basic invocation
response = claude.invoke(
    prompt="Analyze this placement and suggest improvements.",
    add_files=["design_analysis.json", "groups.json"]
)

# Vision invocation
response = claude.invoke_with_image(
    prompt="Review this placement visualization.",
    image_path="group_place/01_group.png"
)

# JSON output
result = claude.invoke_with_json_output(
    prompt="Return placement coordinates as JSON array."
)
```
