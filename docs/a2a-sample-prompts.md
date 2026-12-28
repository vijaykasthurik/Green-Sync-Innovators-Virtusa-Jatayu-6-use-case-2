# A2A Sample Prompts (Executed & Verified)

Every request below was executed against `GET /.well-known/agent-card.json` and `POST /a2a`
using `Authorization: Bearer <A2A_BEARER_TOKEN>`. Replace `<A2A_BEARER_TOKEN>` with the
dedicated token sent privately by email (never committed to the repo).

## 1. Discover Agent Card

**Result:** `HTTP 200 (application/json)`

**Request:**
```http
GET /.well-known/agent-card.json
```

**Response (truncated if long):**
```json
{
  "name": "Circular Compliance Orchestrator",
  "description": "Single-agent A2A v1.0 facade over the full regulatory circular compliance lifecycle: PDF and public https:// URL intake, deterministic page routing and OCR, obligation extraction with blind verification and verbatim quote grounding, adversarial debate, three-way circular/policy/rule comparison and drift detection, Change Intents, rule registry and drafts, backtest scoring, Gate 2 three-signature approvals, shadow runs, staged rollout and rollback, bank policy store, rulebook monitoring, compliance issues, per-role overviews, page diagnostics, and SHA-256 hash-chained audit verification.",
  "version": "1.1.0",
  "supportedInterfaces": [
    {
      "url": "http://testserver/a2a",
      "protocolBinding": "JSONRPC",
      "protocolVersion": "1.0"
    }
  ],
  "capabilities": {
    "streaming": true,
    "pushNotifications": false,
    "stateTransitionHistory": true
  },
  "securitySchemes": {
    "bearerAuth": {
      "type": "http",
      "scheme": "bearer",
      "description": "Dedicated long-lived bearer token configured via A2A_BEARER_TOKEN (with optional A2A_BEARER_TOKEN_EXPIRES_AT and A2A_BEARER_ROLE)."
    },
    "sessionCookie": {
      "type": "apiKey",
      "in": "cookie",
      "name": "cc_session",
      "description": "Authenticated session cookie issued by /api/auth/login, paired with the x-csrf-token header on POST /a2a requests."
    }
  },
  "security": [
    {
      "bearerAuth": []
    },
  
```

## 2. List registered bank rules (`rule_registry_and_drafts`)

**Result:** `HTTP 200 (application/json)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "message/send",
  "params": {
    "skill": "rule_registry_and_drafts",
    "action": "list"
  }
}
```

**Response (truncated if long):**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "message": {
      "role": "agent",
      "parts": [
        {
          "kind": "text",
          "text": "Returned registered rules."
        },
        {
          "kind": "data",
          "data": {
            "items": [
              {
                "rule_id": "RULE-MSE-COLLATERAL-01",
                "subject": "Collateral requirement for MSE credit facilities",
                "live_version": 7,
                "live_share": 100,
                "latest_version": 7,
                "latest_status": "live"
              },
              {
                "rule_id": "RULE-MSE-PREPAY-01",
                "subject": "Pre-payment charges on MSE business loans",
                "live_version": 3,
                "live_share": 100,
                "latest_version": 3,
                "latest_status": "live"
              },
              {
                "rule_id": "RULE-MSE-TAT-01",
                "subject": "Turnaround time for MSE sanction",
                "live_version": 2,
                "live_share": 100,
                "latest_version": 2,
                "latest_status": "live"
              }
            ]
          }
        }
      ],
      "metadata": {
        "telemetry": {
          "duration_ms": 0
        },
        "skill": "rule_registry_and_drafts"
      }
    }
  }
}
```

## 3. Rules waiting for Gate 2 three-signature approval (`rule_lifecycle_rollout`)

**Result:** `HTTP 200 (application/json)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "message/send",
  "params": {
    "skill": "rule_lifecycle_rollout",
    "action": "gate2_waiting"
  }
}
```

**Response (truncated if long):**
```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "message": {
      "role": "agent",
      "parts": [
        {
          "kind": "text",
          "text": "Returned rules waiting for Gate 2 sign-off."
        },
        {
          "kind": "data",
          "data": {
            "items": []
          }
        }
      ],
      "metadata": {
        "telemetry": {
          "duration_ms": 0
        },
        "skill": "rule_lifecycle_rollout"
      }
    }
  }
}
```

## 4. Per-role overview of waiting changes (`role_overview_and_metrics`)

**Result:** `HTTP 200 (application/json)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "message/send",
  "params": {
    "skill": "role_overview_and_metrics",
    "action": "changes"
  }
}
```

**Response (truncated if long):**
```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": {
    "message": {
      "role": "agent",
      "parts": [
        {
          "kind": "text",
          "text": "Returned pending changes awaiting review."
        },
        {
          "kind": "data",
          "data": {
            "items": [],
            "unreadable": []
          }
        }
      ],
      "metadata": {
        "telemetry": {
          "duration_ms": 0
        },
        "skill": "role_overview_and_metrics"
      }
    }
  }
}
```

## 5. Bank policy store — policies available for analysis (`bank_policy_store`)

**Result:** `HTTP 200 (application/json)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "method": "message/send",
  "params": {
    "skill": "bank_policy_store",
    "action": "available"
  }
}
```

**Response (truncated if long):**
```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "result": {
    "message": {
      "role": "agent",
      "parts": [
        {
          "kind": "text",
          "text": "Returned bank policies available for analysis."
        },
        {
          "kind": "data",
          "data": {
            "items": []
          }
        }
      ],
      "metadata": {
        "telemetry": {
          "duration_ms": 0
        },
        "skill": "bank_policy_store"
      }
    }
  }
}
```

## 6. Rulebook monitoring entries (`rulebook_monitoring`)

**Result:** `HTTP 200 (application/json)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 5,
  "method": "message/send",
  "params": {
    "skill": "rulebook_monitoring",
    "action": "entries"
  }
}
```

**Response (truncated if long):**
```json
{
  "jsonrpc": "2.0",
  "id": 5,
  "result": {
    "message": {
      "role": "agent",
      "parts": [
        {
          "kind": "text",
          "text": "Returned rulebook entries."
        },
        {
          "kind": "data",
          "data": {
            "items": []
          }
        }
      ],
      "metadata": {
        "telemetry": {
          "duration_ms": 0
        },
        "skill": "rulebook_monitoring"
      }
    }
  }
}
```

## 7. Lifecycle audit trail (`audit_chain_verification`)

**Result:** `HTTP 200 (application/json)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 6,
  "method": "message/send",
  "params": {
    "skill": "audit_chain_verification",
    "action": "lifecycle_audit"
  }
}
```

**Response (truncated if long):**
```json
{
  "jsonrpc": "2.0",
  "id": 6,
  "result": {
    "message": {
      "role": "agent",
      "parts": [
        {
          "kind": "text",
          "text": "Returned lifecycle audit trail."
        },
        {
          "kind": "data",
          "data": {
            "verified": true,
            "records": [
              {
                "record": "rules",
                "verified": true,
                "events": 6,
                "note": null
              },
              {
                "record": "lifecycle",
                "verified": true,
                "events": 0,
                "note": null
              },
              {
                "record": "issues",
                "verified": null,
                "events": 0,
                "note": "nothing recorded yet"
              }
            ]
          }
        }
      ],
      "metadata": {
        "telemetry": {
          "duration_ms": 15
        },
        "skill": "audit_chain_verification"
      }
    }
  }
}
```

## 8. Streamed SSE compliance issues query (`message/stream`)

**Result:** `HTTP 200 (text/event-stream; charset=utf-8)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 7,
  "method": "message/stream",
  "params": {
    "skill": "compliance_issues",
    "action": "list"
  }
}
```

**Response (truncated if long):**
```text
data: {"jsonrpc":"2.0","id":7,"result":{"statusUpdate":{"state":"working","final":false,"timestamp":"2026-12-26T16:42:00.698411+00:00"}}}

data: {"jsonrpc":"2.0","id":7,"result":{"artifactUpdate":{"artifact":{"artifactId":"skill:compliance_issues","name":"compliance_issues","parts":[{"kind":"text","text":"Returned compliance issues."},{"kind":"data","data":{"issues":[],"armed":false,"open_critical_count":0}}]}}}}

data: {"jsonrpc":"2.0","id":7,"result":{"statusUpdate":{"state":"completed","final":true,"timestamp":"2026-12-26T16:42:00.699414+00:00","metadata":{"telemetry":{"duration_ms":0}}}}}
```

## 9. Analyze public HTTPS PDF URL (NPCI UPI circular)

**Result:** `HTTP 200 (application/json)`

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 8,
  "method": "message/send",
  "params": {
    "url": "https://www.npci.org.in/uploads/UPI_OC_No185_B_FY_2025_26_Addendum_to_OC_185_A_Implementation_of_higher_per_transaction_limit_for_specific_categories_in_UPI_ba517a0902.pdf",
    "allowDuplicate": true
  }
}
```

**Response (truncated if long):**
```json
{
  "jsonrpc": "2.0",
  "id": 8,
  "result": {
    "id": "r-b9c51045d2310fab",
    "status": {
      "state": "submitted",
      "timestamp": "2026-12-26T16:42:01.194733+00:00",
      "message": null
    },
    "artifacts": [],
    "history": [
      {
        "seq": 1,
        "timestamp": "2026-12-26T16:42:01.194733+00:00",
        "stage": "run",
        "kind": "run_queued",
        "status": "info",
        "message": "Waiting to start"
      }
    ],
    "historyTotal": 1,
    "historyTruncated": false,
    "metadata": {
      "telemetry": {
        "duration_ms": 500
      },
      "source_url": "https://www.npci.org.in/uploads/UPI_OC_No185_B_FY_2025_26_Addendum_to_OC_185_A_Implementation_of_higher_per_transaction_limit_for_specific_categories_in_UPI_ba517a0902.pdf",
      "final_url": "https://www.npci.org.in/uploads/UPI_OC_No185_B_FY_2025_26_Addendum_to_OC_185_A_Implementation_of_higher_per_transaction_limit_for_specific_categories_in_UPI_ba517a0902.pdf",
      "source_page_url": null,
      "redirects": 0
    }
  }
}
```

## 10. Plain sentences and A2A 1.0 names

`SendMessage`, `SendStreamingMessage`, `GetTask`, `CancelTask`, `ListTasks` and `SubscribeToTask`
work beside the older names and answer in the A2A 1.0 shape. A sentence is enough for the common
questions:

```json
{"jsonrpc":"2.0","id":9,"method":"SendMessage","params":{"message":{"messageId":"1","role":"ROLE_USER","parts":[{"text":"List the bank's rules"}]}}}
```

Others that work: "Which bank policies do you have?", "Show the obligations of the latest analysis",
"Compare circular, policy and rule", "Is the audit record intact?", and "Analyse https://..." with
a public link. A sentence can never approve, sign, roll out or roll back anything.

A stream now follows a new analysis to its end. A file that was already analysed returns the earlier
task, with `metadata.duplicate: true`; send `allowDuplicate: true` to analyse it again.

If a web page links to a PDF that the site does not give to programs, the text of that web page is
analysed and `metadata.source_note` says so. A direct link to a blocked PDF is still refused.

---

## Live Results for Mentor's Three Example URLs

| URL | Result | Evidence |
| --- | --- | --- |
| `https://www.npci.org.in/uploads/UPI_OC_No185_B_FY_2025_26_Addendum_to_OC_185_A_Implementation_of_higher_per_transaction_limit_for_specific_categories_in_UPI_ba517a0902.pdf` | **OK (`HTTP 200`, `78,927 B`, `%PDF-` verified)** | Fetched directly (`719 ms`, `0` redirects) and passed through `uploads.inspect_and_stage()` |
| `https://rbi.org.in/scripts/NotificationUser.aspx?Id=13782&Mode=0` | **Refused cleanly (`1,984 ms`)** | Real notification HTML page (`196 KB`, F5 cookies `f5_cspm`, `TS0178b498`). Fetcher extracted the linked `rbidocs.rbi.org.in` PDF and followed it, which returned the F5 Bot Defense challenge page instead of `%PDF-` bytes. |
| `https://rbidocs.rbi.org.in/rdocs/notification/PDFs/NT79258FF36ECA8F4886B3B01F55D166C2B2.PDF` | **Refused cleanly (`391 ms`)** | Direct `.PDF` link returns **F5 BIG-IP / Shape Security bot protection**, not a PDF: bare HTTP client gets `HTTP 200 text/html` (`47,849 B`, `TSa07da9d1029`/`TSa07da9d1078` cookies, `window["bobcmn"]` JS challenge); browser `User-Agent` gets **`HTTP 418 Unauthorised Access`**. |

> **Why we do not bypass this:** `rbidocs.rbi.org.in` actively enforces an F5 BIG-IP anti-bot challenge against automated HTTP clients. We refuse to spoof/bypass bot checks and honestly reject non-`%PDF-` responses. For RBI circulars hosted behind `rbidocs.rbi.org.in`, download the PDF in a browser and submit it via base64 `file` part on `POST /a2a` (`message/send`).
