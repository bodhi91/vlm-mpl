"""
Claude Interface for the Multi-Agent Macro Placement Framework.

Provides a wrapper around Claude CLI for invoking the AI model
with various context types (files, directories, images).
"""

import subprocess
import json
import os
from pathlib import Path
from typing import List, Optional, Dict, Any
import logging
import tempfile

logger = logging.getLogger(__name__)


class ClaudeInterface:
    """
    Wrapper for Claude CLI invocations.
    
    Handles:
    - Basic prompt invocation
    - Adding files and directories as context
    - Image-based invocations for visual analysis
    - Output parsing (text, JSON, streaming)
    - Error handling and timeout management
    - Fallback mode when Claude CLI is not available
    """
    
    def __init__(
        self,
        working_dir: Path,
        timeout: int = 600,
        model: str = None,
        dry_run: bool = False
    ):
        """
        Initialize the Claude interface.
        
        Args:
            working_dir: Working directory for Claude CLI execution
            timeout: Timeout in seconds for CLI calls
            model: Optional model override
            dry_run: If True, simulate Claude responses instead of calling CLI
        """
        self.working_dir = Path(working_dir)
        self.timeout = timeout
        self.model = model
        self.dry_run = dry_run
        self.cli_available = False
        
        # Verify Claude CLI is available
        self._verify_claude_cli()
    
    def _verify_claude_cli(self) -> None:
        """Verify that Claude CLI is installed and accessible."""
        # Create environment without ANTHROPIC_API_KEY to use OAuth credentials
        env = os.environ.copy()
        env.pop('ANTHROPIC_API_KEY', None)
        
        try:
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
                
                # Test if credentials are configured
                test_result = subprocess.run(
                    ["claude", "--print", "--dangerously-skip-permissions", "Say OK"],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    env=env
                )
                if test_result.returncode != 0:
                    error_output = test_result.stderr or test_result.stdout or ""
                    if "API key" in error_output or "Invalid" in error_output or "credentials" in error_output.lower():
                        logger.warning(
                            "Claude CLI not authenticated. Running in dry-run mode. "
                            "Run 'claude' to authenticate."
                        )
                        self.dry_run = True
                    else:
                        logger.warning(f"Claude CLI test failed: {error_output[:100]}. Running in dry-run mode.")
                        self.dry_run = True
                else:
                    logger.info("Claude CLI authenticated and working")
            else:
                logger.warning(f"Claude CLI check returned non-zero. Running in dry-run mode.")
                self.dry_run = True
        except FileNotFoundError:
            logger.warning(
                "Claude CLI not found. Running in dry-run mode. "
                "To use full functionality, install Claude CLI: "
                "https://docs.anthropic.com/en/docs/claude-cli"
            )
            self.dry_run = True
        except subprocess.TimeoutExpired:
            logger.warning("Claude CLI version check timed out. Running in dry-run mode.")
            self.dry_run = True
        except Exception as e:
            logger.warning(f"Claude CLI check failed: {e}. Running in dry-run mode.")
            self.dry_run = True
    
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
        # Handle dry-run mode
        if self.dry_run:
            logger.info(f"[DRY-RUN] Would invoke Claude with prompt: {prompt[:100]}...")
            return self._generate_dry_run_response(prompt)
        
        # Build the full prompt with file paths/contents embedded
        full_prompt_parts = []
        
        # Add file contents or paths to prompt
        for file_path in (add_files or []):
            fp = Path(file_path)
            if fp.exists():
                try:
                    # For images, include the path for Claude to read
                    if fp.suffix.lower() in ['.png', '.jpg', '.jpeg', '.gif', '.webp']:
                        full_prompt_parts.append(f"Please analyze the image at: {fp.absolute()}")
                    else:
                        # For text files, embed the content
                        with open(fp, 'r') as f:
                            content = f.read()
                        # Truncate very large files
                        if len(content) > 50000:
                            content = content[:50000] + "\n... (truncated)"
                        full_prompt_parts.append(f"File: {file_path}\n```\n{content}\n```")
                except Exception as e:
                    logger.warning(f"Failed to read file {file_path}: {e}")
            else:
                logger.warning(f"File not found, skipping: {file_path}")
        
        # Add the main prompt
        full_prompt_parts.append(prompt)
        full_prompt = "\n\n".join(full_prompt_parts)
        
        # Save prompt to file for debugging
        prompt_file = self.working_dir / ".claude_prompt.md"
        with open(prompt_file, 'w') as f:
            f.write(full_prompt)
        
        # Build command
        cmd = ["claude"]
        
        # Print mode for non-interactive use
        cmd.append("--print")
        
        # Add system prompt if provided
        if system_prompt:
            cmd.extend(["--system-prompt", system_prompt])
        
        # Add output format
        cmd.extend(["--output-format", output_format])
        
        # Skip permissions for automation
        cmd.append("--dangerously-skip-permissions")
        
        # Add model if specified
        if self.model:
            cmd.extend(["--model", self.model])
        
        import time as time_module
        prompt_size_kb = len(full_prompt) / 1024
        logger.info(f"Claude CLI call starting (prompt: {prompt_size_kb:.1f}KB, timeout: {self.timeout}s)...")
        
        # Execute - unset ANTHROPIC_API_KEY to avoid conflicts with Claude CLI OAuth
        env = os.environ.copy()
        env.pop('ANTHROPIC_API_KEY', None)  # Remove if present to use OAuth credentials
        
        # Retry logic with exponential backoff for transient failures
        max_retries = 3
        for attempt in range(max_retries):
            try:
                start_time = time_module.time()
                
                # Pipe the prompt via stdin for cleaner response (no "I read the file" preamble)
                result = subprocess.run(
                    cmd,
                    cwd=self.working_dir,
                    input=full_prompt,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    env=env
                )
                
                elapsed = time_module.time() - start_time
                response_size_kb = len(result.stdout or '') / 1024
                logger.info(f"Claude CLI completed in {elapsed:.1f}s (response: {response_size_kb:.1f}KB)")
                
                if result.returncode != 0:
                    error_msg = result.stderr or result.stdout or f"Exit code {result.returncode}"
                    
                    # Check if this is a retryable error
                    if result.returncode in [-6, -9, -11, -15]:  # SIGABRT, SIGKILL, SIGSEGV, SIGTERM
                        if attempt < max_retries - 1:
                            import time
                            wait_time = (attempt + 1) * 5  # 5s, 10s, 15s
                            logger.warning(f"Claude CLI crashed (code {result.returncode}), retrying in {wait_time}s... (attempt {attempt + 1}/{max_retries})")
                            time.sleep(wait_time)
                            continue
                    
                    logger.error(f"Claude CLI failed (code {result.returncode}): {error_msg[:500]}")
                    raise RuntimeError(f"Claude CLI failed: {error_msg[:200]}")
                
                if not result.stdout:
                    logger.warning("Claude CLI returned empty response")
                    return "No response from Claude CLI"
                
                return result.stdout
                
            except subprocess.TimeoutExpired:
                if attempt < max_retries - 1:
                    import time
                    wait_time = (attempt + 1) * 5
                    logger.warning(f"Claude CLI timed out, retrying in {wait_time}s... (attempt {attempt + 1}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                logger.error(f"Claude CLI timed out after {self.timeout}s")
                raise RuntimeError(f"Claude CLI timed out after {self.timeout} seconds")
        
        # Should not reach here, but just in case
        raise RuntimeError("Claude CLI failed after all retries")
    
    def _generate_dry_run_response(self, prompt: str) -> str:
        """Generate a simulated response for dry-run mode."""
        # Return appropriate response based on prompt context
        if "DECISION" in prompt:
            return "Based on analysis, the placement appears acceptable.\n\nDECISION: acceptable"
        elif "json" in prompt.lower():
            return '{"status": "dry_run", "message": "Simulated response"}'
        else:
            return "Dry-run mode: Simulated response. Claude CLI is not available."
    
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
        # Handle dry-run mode
        if self.dry_run:
            logger.info(f"[DRY-RUN] Would analyze image: {image_path}")
            return self._generate_dry_run_response(prompt)
        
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
    
    def invoke_for_code_execution(
        self,
        task_description: str,
        code_type: str = "python",
        add_files: Optional[List[str]] = None,
        add_dirs: Optional[List[str]] = None
    ) -> str:
        """
        Invoke Claude to generate and execute code.
        
        Args:
            task_description: Description of the code task
            code_type: Type of code to generate (python, tcl, etc.)
            add_files: Files to add as context
            add_dirs: Directories to add as context
        
        Returns:
            Claude's response including execution results
        """
        prompt = f"""Generate and execute {code_type} code to accomplish the following task:

{task_description}

Execute the code and return the results. If there are any errors, fix them and re-execute."""
        
        return self.invoke(
            prompt=prompt,
            add_files=add_files,
            add_dirs=add_dirs
        )
    
    def invoke_with_json_output(
        self,
        prompt: str,
        add_files: Optional[List[str]] = None,
        add_dirs: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Invoke Claude and parse JSON from the response.
        
        Args:
            prompt: The prompt (should ask for JSON output)
            add_files: Files to add as context
            add_dirs: Directories to add as context
        
        Returns:
            Parsed JSON dictionary
        """
        # Add instruction to output JSON
        json_prompt = f"""{prompt}

Output your response as valid JSON only, with no additional text or markdown formatting."""
        
        response = self.invoke(
            prompt=json_prompt,
            add_files=add_files,
            add_dirs=add_dirs
        )
        
        # Try to extract JSON from response
        try:
            # First try direct parsing
            return json.loads(response)
        except json.JSONDecodeError:
            # Try to find JSON block in response
            import re
            json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group(1))
            
            # Try to find any JSON object
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                return json.loads(json_match.group(0))
            
            logger.error(f"Failed to parse JSON from response: {response[:500]}")
            raise ValueError("Could not parse JSON from Claude response")
    
    def invoke_streaming(
        self,
        prompt: str,
        add_files: Optional[List[str]] = None,
        callback: Optional[callable] = None
    ) -> str:
        """
        Invoke Claude with streaming output.
        
        Args:
            prompt: The prompt to send
            add_files: Files to add as context
            callback: Optional callback for each chunk
        
        Returns:
            Complete response as string
        """
        cmd = ["claude", prompt, "--output-format", "stream-json"]
        
        for file_path in (add_files or []):
            if Path(file_path).exists():
                cmd.extend(["--add-file", str(file_path)])
        
        cmd.append("--dangerously-skip-permissions")
        
        full_response = []
        
        with subprocess.Popen(
            cmd,
            cwd=self.working_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        ) as proc:
            for line in proc.stdout:
                try:
                    chunk = json.loads(line)
                    if "content" in chunk:
                        full_response.append(chunk["content"])
                        if callback:
                            callback(chunk["content"])
                except json.JSONDecodeError:
                    continue
        
        return "".join(full_response)
    
    def create_prompt_from_template(
        self,
        template: str,
        **kwargs
    ) -> str:
        """
        Create a prompt by filling in a template.
        
        Args:
            template: Template string with {placeholders}
            **kwargs: Values to fill in
        
        Returns:
            Filled template string
        """
        try:
            return template.format(**kwargs)
        except KeyError as e:
            logger.error(f"Missing template variable: {e}")
            raise
