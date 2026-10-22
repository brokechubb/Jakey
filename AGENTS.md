# AGENTS.md

This file provides guidance to agentic coding agents working with code in this repository.

## Common Development Commands

### Running the Bot

- **Standard startup**: `./scripts/jakey.sh` - Starts bot with MCP memory server, monitoring, and proper error handling
- **Direct Python**: `python main.py` - Simple startup without additional services
- **Skip MCP server**: `./scripts/jakey.sh --skip-mcp` - Start without memory server

### MCP Memory Server

- **Start MCP server**: `./scripts/start_mcp_server.sh` - Start memory server independently

### Service Management

- **Systemd setup**: `./scripts/setup_systemd.sh` - Install as systemd service
- **Service control**: `./scripts/service_control.sh` - Start/stop systemd service
- **Status check**: `./scripts/check_status.sh` - Check bot and service status
- **PM2 Management**: `pm2 start pm2-ecosystem.yml` - Production process management

## Architecture Overview

### Core Components

**Entry Point & Initialization (`main.py`)**

- Dependency injection container with all services
- Graceful shutdown handling with signal handlers
- File locking to prevent multiple instances
- MCP server health checks
- Automatic reconnection with exponential backoff

**Bot Client (`bot/client.py`)**

- Main Discord bot implementation with discord.py-self
- 35 registered commands across 8 categories
- Advanced message processing with tool integration
- Response uniqueness system to prevent repetition
- Comprehensive error handling and sanitization
- Rate limiting and user permissions

**Configuration (`config.py`)**

- Environment-based configuration with dotenv
- 70+ configurable parameters
- Features: AI models, rate limits, timeouts, admin controls
- System prompt with personality and tool hierarchy
- Guild blacklists and webhook relay mappings

### AI Integration

**AI Provider Management (`ai/ai_provider_manager.py`)**

- Primary: Pollinations API with fallback to OpenRouter
- Automatic failover and restoration logic
- Rate limiting and timeout monitoring
- Response uniqueness enforcement

**Image Generation (`ai/arta.py`)**

- 49 professional artistic styles (Fantasy Art, Van Gogh, etc.)
- 9 aspect ratios for flexible dimensions
- Asynchronous generation with status polling
- Prompt sanitization and Discord mention support

### Tool System

**Tool Manager (`tools/tool_manager.py`)**

- 12 specialized tools for various operations
- Function calling integration with AI providers
- Discord-specific tools for server management
- Memory tools for user preference storage

**Key Tools:**

- `web_search` - Self-hosted SearXNG integration
- `crypto_price` - CoinMarketCap API integration
- `discord_*` tools - Server and channel management
- `remember_user_*` - Memory system with MCP backend

### Database & Storage

**SQLite Database (`data/` directory)**

- Async operations with aiosqlite
- Conversation history and user preferences
- FatTips transaction tracking and balance history
- Airdrop claiming records

**MCP Memory Server (`tools/mcp_memory_server.py`)**

- Optional external memory service
- Dynamic port assignment
- HTTP API with health endpoints
- Persistent storage across bot restarts

## Key Dependencies

### ⚠️ CRITICAL: discord.py-self vs discord.py

**THIS PROJECT USES discord.py-self, NOT REGULAR discord.py!**

- **discord.py-self**: Primary Discord self-bot framework - this is the ONLY dependency used for Discord functionality
- **URGENT**: Do NOT use regular discord.py - they are fundamentally different libraries
- **CRITICAL DIFFERENCES**:
    - **NO INTENTS**: discord.py-self does NOT use intents parameter - this will cause errors if added
    - **User Accounts vs Bot Accounts**: discord.py-self enables user account automation, not bot accounts
    - **Self-Bot Specific**: Designed for self-bots running on user accounts, not official bot applications
    - **API Differences**: While compatible with discord.py syntax, some features work differently or are removed

### 🚨 IMPORTANT USAGE NOTES

- **NEVER** add `intents=` parameter to client initialization - this will break discord.py-self
- **USE**: `discord.Client()` or `commands.Bot(command_prefix='!', self_bot=True)`
- **AVOID**: Any discord.py documentation that mentions intents, bot tokens, or developer portals
- **REMEMBER**: This is a self-bot project using user accounts, not a bot application

### Installation

```bash
pip install -U discord.py-self  # NOT discord.py!
```

### External APIs

- **Pollinations API**: Primary AI text/image generation
- **OpenRouter**: Fallback AI provider when Pollinations fails
- **Arta API**: Professional artistic image generation (49 styles)
- **CoinMarketCap**: Cryptocurrency price data
- **SearXNG**: Self-hosted web search (localhost:8086 or public instances)
- **FatTips**: Discord cryptocurrency tipping bot (Solana-based tipping, airdrops, rain)
- **Xenobia**: The admin bot in the same server. Shares the moderation ledger (warnings, strikes, audit trail, approval queue). Loopback only. See `docs/XENOBIA_MODERATION_LEDGER.md`

### Xenobia Shared Moderation Ledger

Xenobia (a bot account, not a self-bot) runs alongside Jakey in the primary
guild and keeps the moderation domain. In the guilds listed in
`XENOBIA_GUILD_IDS`, a moderation action is offered to Xenobia first:
timeouts apply immediately and are written back, kicks and bans are filed for
administrator approval. **Every other guild has no Xenobia and keeps Jakey's
existing behaviour untouched.** A Xenobia outage degrades to Jake's direct
behaviour (`XENOBIA_FAIL_MODE=open`, the default), never the other way round.

**Warn first, time out second.** Before a timeout, Jakey asks Xenobia whether
the target has a warning on record. No warning means the tool files one and
reports the user as warned instead of timing them out; the next offence gets
the timeout. Lifting a timeout (duration 0) never warns, and a guild outside
`XENOBIA_GUILD_IDS` is skipped entirely, so the other four servers Jakey
lives in still time out directly. That restriction is deliberate — see
`docs/XENOBIA_MODERATION_LEDGER.md`.

```bash
XENOBIA_MODERATION_SYNC_ENABLED=true
XENOBIA_API_URL=http://127.0.0.1:8444
XENOBIA_API_SECRET=<shared secret, must match Xenobia's>
XENOBIA_GUILD_IDS=1412350608786325536
XENOBIA_FAIL_MODE=open
```

**Jakey's personality is fixed.** The MODERATION section of `SYSTEM_PROMPT`
describes the new authority model; the personality, rules and lore are
untouched and there is no persona selector.

### FatTips API Requirements

**API Key Ownership**: Each FatTips API key is tied to a specific Discord user/wallet. The API validates that `creatorDiscordId`/`fromDiscordId` matches the API key owner.

**Required Environment Variables**:
```bash
FATTIPS_ENABLED=true
FATTIPS_API_KEY=your_api_key_from_fattips_dashboard
FATTIPS_API_URL=https://codestats.gg/api
FATTIPS_JAKEY_DISCORD_ID=your_discord_user_id

# Trivia Tips (optional)
TRIVIA_TIP_ENABLED=true
TRIVIA_TIP_AMOUNT=0.05  # USD amount
TRIVIA_TIP_TOKEN=SOL     # Token to tip (SOL, USDC, USDT)
```

### Core Python Packages

- `discord.py-self`: Discord self-bot framework
- `aiohttp`: Async HTTP client for API calls
- `aiosqlite`: Async SQLite database operations
- `python-dotenv`: Environment variable management
- `pytz`: Timezone handling for time/date commands

## Development Guidelines

### Command System

- Commands use `%` prefix (e.g., `%help`, `%image`, `%bal`)
- FatTips commands (`%bal`, `%transactions`, `%tip`) are admin-only
- Admin commands require user ID in `ADMIN_USER_IDS` env var
- All commands support comprehensive help with examples
- Rate limiting enforced per user (configurable)

### Trivia System

- Trivia games have a **30-second timeout** for answers
- Users have unlimited attempts within the time limit
- Correct answers trigger celebration message
- **Trivia Tips**: When enabled, winners receive automatic tips via FatTips
  - Default: $0.05 USD in SOL
  - Configurable via `TRIVIA_TIP_ENABLED`, `TRIVIA_TIP_AMOUNT`, `TRIVIA_TIP_TOKEN`

### Embed Reading

- Jakey processes message embeds (link previews, images) when text content is empty
- Extracts embed title, description, and URL for AI processing
- Enables responses to link-only messages

### Error Handling

- Sanitized error messages for user-facing responses
- Full error details logged for debugging
- Graceful degradation when external services fail
- Automatic reconnection for Discord connectivity issues

### Testing Strategy

- 44 comprehensive unit tests covering all major features
- Test modules follow `test_*.py` naming convention
- Tests verify commands, database operations, API integration
- Mock external dependencies for reliable testing

### Configuration Management

- All secrets in `.env` file (never in code)
- Feature flags for enabling/disabling components
- Comprehensive default values for all settings
- Environment-specific overrides supported

### Security Considerations

- Input sanitization for all user inputs
- SQL injection protection with parameterized queries
- Rate limiting to prevent abuse
- Admin-only commands with proper authorization
- Guild blacklist support for selective response

## Code Style Guidelines

### Imports

- Standard library imports first, then third-party, then local imports
- Group imports logically with blank lines between groups
- Use explicit imports (`from module import Class`) rather than wildcards

### Formatting

- Line length: 88 characters (default Black formatting)
- Indentation: 4 spaces
- Use double quotes for strings unless single quotes are needed for escaping

### Types and Naming

- Use type hints for function parameters and return values
- Variable names: snake_case
- Class names: PascalCase
- Constants: UPPER_SNAKE_CASE

### Error Handling

- Prefer specific exception handling over broad except clauses
- Always log errors with context
- Use f-strings for error messages

### Testing

- Use unittest framework
- Test files named test\_\*.py
- Test classes inherit from unittest.TestCase
- Test methods start with test\_
- Mock external dependencies

### Additional Rules

- No inline comments unless explaining complex logic
- Keep functions focused and small
- Use docstrings for all public functions and classes

## Project Structure

### 📁 Directory Layout

```
Jakey/
├── data/              # Database and data storage
│   ├── __init__.py
│   └── database.py
├── tools/             # Tool implementations and servers
│   ├── __init__.py
│   ├── tool_manager.py
│   ├── mcp_memory_client.py
│   └── mcp_memory_server.py
├── ai/                # AI service integrations
├── bot/               # Discord bot core
├── utils/             # Utility functions
├── tests/             # Test suite
├── docs/              # Documentation (all .md files moved here)
└── media/             # Media generation
```

### Message Relay Configuration

The message relay feature now uses webhooks exclusively instead of direct channel-to-channel relaying. This provides better compatibility and functionality for self-bots.

#### Environment Variables

- `WEBHOOK_RELAY_MAPPINGS`: JSON format mapping source channels to webhook URLs
    - Example: `{"123456789": "https://discord.com/api/webhooks/987654321/webhook_token"}`
    - Maps source channel IDs to target webhook URLs where messages should be relayed

- `RELAY_MENTION_ROLE_MAPPINGS`: JSON format mapping webhooks to role IDs for mentions
    - Example: `{"https://discord.com/api/webhooks/987654321/webhook_token": "111222333"}`
    - Maps webhook URLs to role IDs that should be mentioned when messages are relayed through them

- `USE_WEBHOOK_RELAY`: Enable or disable webhook relay functionality (default: true)
    - Set to `"true"` to use webhook-based relaying exclusively
    - Set to `"false"` to disable (though relay functionality will not work properly)

```

### 🔧 Key Components

#### Data Layer (`data/`)

- **database.py**: SQLite database manager for user data, memories, and configurations
- All database operations centralized in this module

#### Tools Layer (`tools/`)

- **tool_manager.py**: Main tool orchestrator with rate limiting and fallback logic
- **mcp_memory_client.py**: HTTP client for MCP memory server integration
- **mcp_memory_server.py**: HTTP API server for enhanced memory operations
- **Auto-started**: MCP memory server starts automatically with `./jakey.sh`

#### MCP Memory Integration

- **Server**: HTTP API on dynamically assigned port with health check endpoint
- **Client**: Async HTTP client with dynamic port discovery and intelligent logging
- **Fallback**: Graceful degradation to SQLite when MCP server unavailable
- **Rate Limiting**: Built-in rate limiting for memory operations
- **Smart Logging**: Rate-limited logging to prevent log spam
  - Errors always logged at INFO level
  - Routine operations (memory search/storage) logged at DEBUG level with 30s cooldown
  - Operation summaries available for monitoring
  - Verbose mode available via `MCP_VERBOSE_LOGGING=true` environment variable
- **Configuration**: Controlled via `MCP_MEMORY_ENABLED` environment variable

### 🚀 Startup Process

1. **MCP Memory Server**: Starts automatically on a random available port
2. **Port Discovery**: Server writes port to `.mcp_port` file for client discovery
3. **Health Check**: Verifies MCP server is responsive on the dynamic port
4. **Main Bot**: Starts with MCP memory integration enabled
5. **Cleanup**: MCP server shuts down gracefully and removes port file when bot exits

### 🧪 Testing

#### MCP Memory Tests

- **Location**: `tests/test_mcp_memory_integration.py`
- **Coverage**: 10 tests covering client, server, and integration scenarios
- **Features**: Connection handling, fallback behavior, rate limiting
- **Command**: `python -m tests.test_mcp_memory_integration`

#### Full Test Suite

- **Total Tests**: 81 tests (including 10 MCP integration tests)
- **Command**: `python -m tests.test_runner`
- **Categories**: Unit tests, integration tests, MCP memory tests

## 🚨 Common discord.py-self Errors to Avoid

### Error: "missing 1 required keyword-only argument: 'intents'"

**CAUSE**: Using regular discord.py syntax with discord.py-self
**SOLUTION**: Remove `intents=` parameter completely
**WRONG**: `client = discord.Client(intents=intents)`
**CORRECT**: `client = discord.Client()`

### Error: "missing 1 required keyword-only argument: 'intents'" with Bot

**CAUSE**: Using discord.py Bot syntax with discord.py-self
**SOLUTION**: Use `self_bot=True` instead of intents
**WRONG**: `bot = commands.Bot(command_prefix='!', intents=intents)`
**CORRECT**: `bot = commands.Bot(command_prefix='!', self_bot=True)`

### Error: Bot token or application ID related issues

**CAUSE**: Following discord.py bot setup guides
**SOLUTION**: Remember this is a self-bot using USER ACCOUNT tokens, not bot tokens
**WRONG**: Using Discord Developer Portal for bot setup
**CORRECT**: Using user account token from browser/dev tools

### Error: Features not working (slash commands, UI components, etc.)

**CAUSE**: discord.py-self has limitations compared to discord.py
**SOLUTION**: User accounts cannot use bot-specific features like:

- Application commands (slash commands)
- Discord UI components (modals, select menus, etc.)
- Bot-only intents and privileges
  **REMEMBER**: Self-bots have different capabilities than official bots
## Key Files to Understand

- **`main.py`** - Application entry point and dependency setup
- **`config.py`** - All configuration options and environment variables
- **`bot/client.py`** - Core Discord bot implementation with message processing
- **`bot/commands.py`** - All 35 bot commands with admin controls and error handling
- **`tools/tool_manager.py`** - AI tool integration and function calling system
- **`ai/ai_provider_manager.py`** - Multi-provider AI system with failover
- **`ai/pollinations.py`** - Primary AI API integration with response uniqueness
- **`ai/openrouter.py`** - Fallback AI provider for reliability
- **`utils/fattips_manager.py`** - Cryptocurrency tipping integration (FatTips API)
- **`utils/xenobia_client.py`** - Shared moderation ledger client (Xenobia admin bot)
- **`data/database.py`** - SQLite database operations for conversation/memory
- **`tests/test_runner.py`** - Test suite execution and reporting

## 🚨 Common discord.py-self Errors to Avoid

### Error: "missing 1 required keyword-only argument: 'intents'"

**CAUSE**: Using regular discord.py syntax with discord.py-self
**SOLUTION**: Remove `intents=` parameter completely
**WRONG**: `client = discord.Client(intents=intents)`
**CORRECT**: `client = discord.Client()`

### Error: "missing 1 required keyword-only argument: 'intents'" with Bot

**CAUSE**: Using discord.py Bot syntax with discord.py-self
**SOLUTION**: Use `self_bot=True` instead of intents
**WRONG**: `bot = commands.Bot(command_prefix='!', intents=intents)`
**CORRECT**: `bot = commands.Bot(command_prefix='!', self_bot=True)`

### Error: Bot token or application ID related issues

**CAUSE**: Following discord.py bot setup guides
**SOLUTION**: Remember this is a self-bot using USER ACCOUNT tokens, not bot tokens
**WRONG**: Using Discord Developer Portal for bot setup
**CORRECT**: Using user account token from browser/dev tools

### Error: Features not working (slash commands, UI components, etc.)

**CAUSE**: discord.py-self has limitations compared to discord.py
**SOLUTION**: User accounts cannot use bot-specific features like:

- Application commands (slash commands)
- Discord UI components (modals, select menus, etc.)
- Bot-only intents and privileges
  **REMEMBER**: Self-bots have different capabilities than official bots
```

## AI Model Recommendations

### Local Models (OpenAI-Compatible @ localhost:8317)

The bot uses a local AI endpoint with automatic model capability detection and tool support filtering.

#### ✅ Recommended Models (Full Tool Support)

**These models support all 42 function/tool calls without issues:**

1. **`qwen3-coder-plus`** ⭐ BEST OVERALL
   - Default model (configured in `.env`)
   - Fast responses (2-4s), coherent output
   - Full tool support for web search, crypto prices, Discord management
   - Use for: General conversation, tool usage, coding assistance

2. **`qwen3-max`**
   - High quality for complex reasoning tasks
   - Slower but more accurate than qwen3-coder-plus
   - Full tool support
   - Use for: Complex analysis, detailed responses

3. **`gemini-2.5-flash`**
   - Very fast responses
   - Reliable and stable
   - Full tool support
   - Use for: Quick answers, simple tasks

#### 🔧 Conversation-Only Models (No Tool Support)

**These models work well but CANNOT use function calling (tools disabled automatically):**

4. **`glm-4.6`** - Stable conversation without tools
5. **`deepseek-v3`** / **`deepseep-v3.1`** / **`deepseek-v3.2`** - Intelligent but corrupted with tools

#### ❌ Broken Models (Avoid)

**DO NOT USE - produce garbled output:**

- **`qwen3-coder-flash`** - Generates random words, mixed languages, code artifacts
- **`glm4.5-air`** - Unstable, random corruption

### How Tool Filtering Works

The bot automatically detects model capabilities in `bot/client.py`:

```python
# Check if current model supports tools
model_supports_tools = self._model_supports_tools(self.current_model)
if not model_supports_tools:
    logger.info(f"Model '{self.current_model}' does not support tools, disabling function calling")
    available_tools = None  # Disable all 42 tools
```

**Blacklist** (no tools): `qwen3-coder-flash`, `deepseek-v3`, `glm4.5-air`  
**Whitelist** (full tools): `qwen3-coder-plus`, `qwen3-max`, `gemini-2.5-flash`

### Special Cases: Text-Embedded Tool Calls

Some models output tool calls as text instead of using the API `tool_calls` field. These are still extracted and executed:

- **`cogito-2.1`** — Uses `<|tool▁candidate▁N|>tool_name\n```json\n{args}\n```<|tool▁cope|>` format. Extracted by `TOOL_CANDIDATE_PATTERN` in `extract_text_tool_calls`.

### Model Commands

- **View available models**: `%models` - Shows recommended models with tool support indicators
- **Switch model**: `%model qwen3-coder-plus` - Change current model
- **Check current model**: `%model` (no arguments)

### Troubleshooting Model Issues

**Getting garbled output like "💢 What tf did u need? Just taunted DAWN_myinkaliciös brigands..."?**

This happens when:
1. Model is corrupted with tool definitions (42 function schemas overwhelm the context)
2. Using a blacklisted model that doesn't support function calling properly

**Solution:**
```bash
%model qwen3-coder-plus  # Switch to stable model
```

**Check logs for automatic filtering:**
```bash
tail -f /home/chubb/bots/JakeySelfBot/logs/jakey_selfbot.log | grep -E "blacklist|does not support tools"
```

Expected output:
```
INFO bot.client Model 'deepseek-v3' is blacklisted from using tools
INFO bot.client Model 'deepseek-v3' does not support tools, disabling function calling
```

### Model Configuration

**Default model** (in `.env`):
```env
OPENAI_COMPAT_DEFAULT_MODEL=qwen3-coder-plus
```

**Local endpoint** (in `.env`):
```env
OPENAI_COMPAT_API_URL=http://localhost:8317/v1/chat/completions
OPENAI_COMPAT_MODELS_URL=http://localhost:8317/v1/models
```

**OpenRouter fallback** (when local endpoint unavailable):
```env
OPENROUTER_ENABLED=true
OPENROUTER_DEFAULT_MODEL=meta-llama/llama-3.3-70b-instruct:free
```

For detailed model information, see: `docs/MODEL_RECOMMENDATIONS.md`

