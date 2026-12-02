# FSC v2.1 — `device/status/fetch` changes

Downstream: **FSC** `GET /api/v1/device/status/fetch` (DeviceStatus Controller).
Baseline: FSC v2.0 (generic `propertyName`/`propertyValue` key-value list).
File: `fsc-swagger-v2.1.json` / `.html`.

## 1. Request — add a field-subset filter

| Param | In | Required | Notes |
|---|---|---|---|
| `familyId` | query | no | All members of the family (unchanged) |
| `msisdn` | query | no | One member's device (unchanged) |
| **`properties`** | query | **no (new)** | Repeatable / CSV list of the field names below. **Omit → fetch all.** |

`properties` enum (request only the fields you need):
`batteryStatus`, `ringerStatus`, `networkStrength`, `networkType`,
`lastSeenOnNetworkTime`, `unreachability`, `permissions`, `location`, `networkLastLocation`.

Example — only battery + ringer + signal for one member:
```
GET /api/v1/device/status/fetch?msisdn=98XXXXXX01&properties=batteryStatus&properties=ringerStatus&properties=networkStrength
```

## 2. Response — typed fields replace the generic KV pair

`ResponseDeviceStatus` (`propertyName`/`propertyValue`) is **removed**. Each
`ResponseDeviceStatusInfo` entry now carries typed fields with enums:

| Field | Type | Enum values |
|---|---|---|
| `msisdn` | string | — |
| `batteryStatus` | enum | `CRITICAL` `LOW` `MEDIUM` `HIGH` `FULL` `CHARGING` `UNKNOWN` |
| `batteryPercent` | int (0–100) | — |
| `ringerStatus` | enum | `SILENT` `VIBRATE` `NORMAL` `DND` `UNKNOWN` |
| `networkStrength` | enum | `NO_SIGNAL` `POOR` `MODERATE` `GOOD` `EXCELLENT` `UNKNOWN` |
| `networkType` | enum | `5G` `4G` `LTE` `3G` `2G` `WIFI` `NONE` `UNKNOWN` |
| `lastSeenOnNetworkTime` | date-time | — |
| `unreachability` | enum | `REACHABLE` `UNREACHABLE_NO_NETWORK` `UNREACHABLE_SWITCHED_OFF` `UNREACHABLE_AIRPLANE_MODE` `UNREACHABLE_UNKNOWN` `UNKNOWN` |
| `permissions` | `DevicePermission[]` | see below |
| `location` | `DeviceLocation` | handset/GPS fix |
| `networkLastLocation` | `DeviceLocation` | NETWORK/LBS fallback fix |

Only the fields named in `properties` are populated; the rest are null/omitted.

### New shared definitions

**`DevicePermission`**
- `permissionType` enum: `LOCATION` `BACKGROUND_LOCATION` `NOTIFICATION` `MOTION_FITNESS` `BATTERY_OPTIMISATION` `PRECISE_LOCATION`
- `status` enum: `GRANTED` `DENIED` `RESTRICTED` `NOT_REQUESTED` `UNKNOWN`

**`DeviceLocation`** (reused by `location` and `networkLastLocation`)
- `latitude`, `longitude` (double), `accuracyMeters` (int), `address` (string),
  `source` enum: `GPS` `NETWORK_LBS` `WIFI` `CELL` `UNKNOWN`, `capturedAt` (date-time)

`location` vs `networkLastLocation`: `location` is the handset/GPS fix; `networkLastLocation`
is the network/LBS-derived last-known fix used as a fallback when the handset fix is stale or absent.

## 3. Unchanged
- Envelope (`ResponseDeviceStatusDataPojo` → `familyId` + `deviceStatusInfos[]`) is unchanged.
- All other FSC paths/definitions are unchanged from v2.0.
