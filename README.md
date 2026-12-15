[![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/gwyntel/smartthings_oven_control)

# SmartThings Oven Control

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/v/release/gwyntel/smartthings_oven_control)](https://github.com/gwyntel/smartthings_oven_control/releases)
[![License: MIT](https://img.shields.io/github/license/gwyntel/smartthings_oven_control)](https://github.com/gwyntel/smartthings_oven_control/blob/main/LICENSE)

A Home Assistant custom integration for controlling Samsung SmartThings ovens using REST API calls with tokens from HA's SmartThings integration.

## 🚀 Features

- **Oven Mode Selection**: Choose from the modes your oven currently supports, read live from the device
- **Temperature Control**: Set cooking temperature within the selected mode's range, in the oven's own unit (°C or °F)
- **Cook Time Setting**: Set cooking duration within the limits the oven reports for the selected mode
- **Start Cooking Button**: Execute stored mode/temperature/time settings
- **Time Sync Button**: Sync oven clock with Home Assistant's time
- **Device Registry Integration**: Creates a dedicated oven device in HA
- **User-Friendly Setup**: Simple device ID input via config flow

## 📋 Requirements

- Home Assistant 2025.3.0 or later
- SmartThings integration configured in Home Assistant
- A Samsung SmartThings oven (e.g. DA-KS-RANGE-0101X, DA-KS-OVEN-0107X)
- Valid SmartThings access token (automatically retrieved from HA's config)

## 🛠️ Installation

### Via HACS (Recommended)

1. Open HACS in Home Assistant
2. Go to "Integrations"
3. Click the three dots menu and select "Custom repositories"
4. Add `https://github.com/gwyntel/smartthings_oven_control` with category "Integration"
5. Search for "SmartThings Oven Control" and install
6. Restart Home Assistant
7. Go to Settings > Devices & Services > Add Integration
8. Search for "SmartThings Oven Control"
9. Enter your SmartThings device ID from the SmartThings app
10. Optionally provide a friendly name (defaults to "Oven")

### Manual Installation

1. Copy the `smartthings_oven_control` folder to your Home Assistant `custom_components` directory
2. Restart Home Assistant
3. Go to Settings > Devices & Services > Add Integration
4. Search for "SmartThings Oven Control"
5. Enter your SmartThings device ID from the SmartThings app
6. Optionally provide a friendly name (defaults to "Oven")

## 📖 Usage

After setup, you'll have 5 entities available:

- **Select Entity**: Oven mode selection - options follow what the oven currently supports
- **Number Entity**: Temperature control - range and step follow the selected mode; a value outside the new mode's range is reset to that mode's default
- **Number Entity**: Cook time control (minutes) - limits follow the selected mode
- **Button Entity**: Start cooking with stored settings
- **Button Entity**: Sync oven time with HA

The entities will be grouped under a single "Oven Control" device in Home Assistant.

## 🔧 Supported Ovens, Modes and Temperature Ranges

Modes, temperature limits, cook-time limits and the temperature unit are read from the oven itself (`GET /devices/{device_id}/status`), so the list matches your model and region:

- **Newer Samsung ovens** (e.g. `DA-KS-OVEN-0107X`, European built-in ovens) publish `samsungce.kitchenModeSpecification`. Every mode it lists as startable with a temperature is offered, with that mode's own range, step and cook-time limits. Modes that can't be started remotely (e.g. Autocook) and maintenance cycles without a temperature (e.g. Steam Clean, Drain, Descale) are not offered.
- **Ovens with a cavity separator** (Dual Cook): the mode list and ranges follow the separator. With it installed, the upper cavity's modes are offered; with it removed, the full single-cavity modes. If the selected mode disappears, the integration falls back to the oven's default mode.
- **Older ovens without a mode specification** (e.g. the US `DA-KS-RANGE-0101X` range) use built-in defaults:
  - **Bake**, **ConvectionBake**, **ConvectionRoast**: 175-550°F
  - **KeepWarm**, **BreadProof**: 95-550°F
  - **AirFryer**: 350-500°F
  - **Dehydrate**: 100-225°F
  - **Broil**, **SelfClean**, **SteamClean**: no temperature setting

Newer ovens are started with a batch of `samsungce.ovenMode.setOvenMode`, `ovenSetpoint.setOvenSetpoint`, `samsungce.ovenOperatingState.setOperationTime` and `samsungce.ovenOperatingState.start` commands; older ones with a single `ovenOperatingState.start` command.

## 🌐 API Integration

This integration uses SmartThings REST API endpoints:
- `POST /devices/{device_id}/commands` for oven control
- `GET /devices/{device_id}/status` (polled every 5 minutes and before each start) for supported modes and limits
- Automatically retrieves tokens from HA's SmartThings integration
- Refreshes the SmartThings access token automatically when it expires
- No need to manually configure API credentials

## ⚙️ Configuration

The integration requires only your SmartThings device ID, which can be found in the SmartThings mobile app under your oven's device settings.

## 🔧 Troubleshooting

- **"Invalid handler specified" error**: Ensure you're using the correct version of Home Assistant (2025.3.0+)
- **Device not found**: Verify the device ID is correct in the SmartThings app
- **Temperature validation errors**: Temperature ranges are enforced based on the selected oven mode
- **A mode is missing**: Only modes the oven reports as remotely startable right now are offered. On Dual Cook ovens the list changes when the cavity separator is inserted or removed (picked up within 5 minutes)
- **Oven doesn't start**: Make sure remote control is enabled on the oven itself
- **API errors**: Check that your SmartThings integration is properly configured and tokens are valid
- **401 / "token may be expired"**: The token is now refreshed automatically and the request retried once. Persistent 401s mean the SmartThings integration itself needs reauthenticating (Settings > Devices & Services > SmartThings)

## 🤝 Contributing

Contributions are welcome! Please read our [Contributing Guidelines](CONTRIBUTING.md) and [Code of Conduct](CODE_OF_CONDUCT.md).

## 🛡️ Security

Please read our [Security Policy](SECURITY.md) for information about reporting vulnerabilities.

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🙏 Acknowledgments

- Thanks to the Home Assistant community for their excellent documentation and examples
- Special thanks to the SmartThings API for providing the integration points
