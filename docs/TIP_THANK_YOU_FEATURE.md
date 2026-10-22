# Tip Thank You Feature

## Overview

The Tip Thank You feature automatically sends personalized thank you messages when Jakey receives cryptocurrency tips via the FatTips API. This feature enhances community engagement by acknowledging tips with friendly, randomized responses.

## Features

- **Automatic Detection**: Automatically detects when Jakey receives tips via the FatTips API
- **Personalized Messages**: Sends randomized thank you messages with emojis
- **Configurable**: Fully configurable via environment variables
- **Cooldown System**: Prevents spam with configurable cooldown periods
- **Channel Selection**: Intelligently selects appropriate channels to send thank you messages
- **Error Handling**: Gracefully handles errors and edge cases

## Configuration

The feature is configured using environment variables in `.env`:

```env
# Enable/disable the tip thank you feature
TIP_THANK_YOU_ENABLED=true

# Comma-separated list of thank you messages
TIP_THANK_YOU_MESSAGES=Thanks for the tip bro! 🙏,Appreciate the tip! 💰,Thanks for the love! ❤️,You're the real MVP! 🎯,Thanks for looking out! 🤝

# Comma-separated list of emojis to append to messages
TIP_THANK_YOU_EMOJIS=🙏,💰,❤️,🎯,🤝,💀,💥,🎵

# Cooldown period in seconds (default: 300 = 5 minutes)
TIP_THANK_YOU_COOLDOWN=300
```

## How It Works

### 1. Transaction Detection
`FatTipsManager.send_tip()` and `send_batch_tip()` check whether Jakey is the
recipient. When he is, the acknowledgment is triggered directly from the API
response — no message scraping is involved.

### 2. Message Generation
When a tip is received:
- A random thank you message is selected from the configured list
- A random emoji is selected from the configured list
- Messages are formatted as: `<@sender> {message} {emoji}`

### 3. Channel Selection
The feature finds an appropriate channel by:
- Checking all guilds where both Jakey and the sender are present
- Looking for text channels where Jakey has send permissions
- Ensuring the sender can view the channel
- Selecting the first suitable channel found

### 4. Cooldown System
- Tracks the last thank you time for each user
- Respects the configured cooldown period
- Prevents spamming users with multiple thank you messages

## Example Usage

### When someone tips Jakey:
```
@User sent @Jakey 0.001 BTC (≈ $50.00)
```

### Jakey automatically responds:
```
@User Thanks for the tip bro! 🙏
```

## Testing

The feature includes comprehensive test coverage:

```bash
# Run tip thank you tests
python -m unittest tests.test_tip_thank_you -v

# Run all tests to ensure no regressions
python -m unittest discover tests -v
```

### Test Coverage
- ✅ Configuration enable/disable functionality
- ✅ Cooldown tracking and enforcement
- ✅ Transaction parsing (tip received vs tip sent)
- ✅ Thank you message formatting
- ✅ Channel selection logic
- ✅ Error handling scenarios
- ✅ Integration testing

## Implementation Details

### Core Components

1. **Configuration** (`config.py`):
   - Environment variable handling
   - Default values and validation

2. **FatTips Manager** (`utils/fattips_manager.py`):
   - Thank you message generation (`_send_tip_received_acknowledgment`)
   - Channel selection algorithm
   - Cooldown management (`thank_you_cooldown`)

3. **Bot Integration** (`bot/client.py`):
   - Supplies the bot instance used to find guilds and channels

### Key Methods

#### `_send_tip_received_acknowledgment()`
Triggered from `send_tip()` / `send_batch_tip()` when Jakey is the recipient.
Respects the per-sender cooldown before sending.

#### `_send_tip_thank_you()`
Sends thank you messages:
- Validates configuration and cooldown
- Generates random message and emoji
- Finds suitable channel
- Sends message with error handling

### Transaction Type Detection

The feature uses sophisticated logic to determine transaction types:

```python
# Analyzes title and description structure
# Looks for bot's position in "sender sent recipient" format
# Correctly identifies sent vs received transactions
```

## Error Handling

The feature gracefully handles various error scenarios:

- **No suitable channel**: Logs warning and continues
- **Permission errors**: Catches Discord exceptions and logs errors
- **Configuration issues**: Validates settings before processing
- **Network issues**: Handles async operation failures

## Performance Considerations

- **Minimal overhead**: Only fires on a successful tip API response
- **Efficient caching**: Uses in-memory cooldown tracking
- **Async operations**: Non-blocking message sending
- **Rate limiting**: Respects Discord rate limits naturally

## Security Considerations

- **Bot validation**: Only fires when the API confirms Jakey received the tip
- **Permission checking**: Verifies channel permissions before sending
- **No sensitive data**: Only sends public thank you messages
- **User privacy**: Only mentions users who have already interacted publicly

## Troubleshooting

### Common Issues

**Thank you messages not sending:**
1. Check `TIP_THANK_YOU_ENABLED=true` in configuration
2. Verify `FATTIPS_JAKEY_DISCORD_ID` matches the wallet owner
3. Ensure bot has send permissions in target channels

**Messages sending to wrong channels:**
1. Verify channel permissions for both bot and recipient
2. Check guild membership for both users
3. Review channel selection logic in logs

**Cooldown not working:**
1. Verify `TIP_THANK_YOU_COOLDOWN` setting
2. Check bot restarts (cooldown is in-memory only)

### Debug Logging

Enable debug logging to troubleshoot:

```python
import logging
logging.getLogger('utils.fattips_manager').setLevel(logging.DEBUG)
```

## Future Enhancements

Potential improvements for future versions:

- **Persistent cooldown**: Store cooldown in database for bot restarts
- **Custom messages per user**: User-specific thank you preferences
- **Message analytics**: Track engagement and response rates
- **Multi-language support**: Localized thank you messages
- **Tip amount scaling**: Different messages based on tip size

## Contributing

When modifying this feature:

1. **Add tests**: Ensure comprehensive test coverage for new features
2. **Update documentation**: Keep this document current
3. **Test integration**: Send a small tip through the FatTips API to verify
4. **Consider edge cases**: Handle unusual transaction formats gracefully

---

*This feature is part of Jakey's community engagement system.*