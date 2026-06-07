"""Domain-specific exceptions used across the bot."""


class BotError(Exception):
    """Base error."""


class ConfigError(BotError):
    """Invalid configuration."""


class GroqAPIError(BotError):
    """Groq API failure (after all retries)."""


class GroqRateLimitError(GroqAPIError):
    """429 received."""


class JavaParseError(BotError):
    """Could not parse a Java file with javalang."""


class BuildError(BotError):
    """Maven/Gradle build failed."""


class TestFailureError(BotError):
    """Tests failed after fixes."""


class GitOpsError(BotError):
    """Git or GitHub operation failed."""


class FixApplyError(BotError):
    """Could not safely apply an AI-generated fix."""
