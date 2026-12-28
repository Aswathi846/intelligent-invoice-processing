# Security and responsible use

- Use the provided fictional data or your own synthetic documents. Do not upload sensitive or personal financial records to this demo.
- The default server binds to localhost. Optional shared bearer token is not full identity management or role-based access control. Review actor names are self-reported, not authenticated identities. Do not expose the demo to the public Internet.
- The database retains invoice payloads, extracted text and history. This can contain sensitive information; do not commit var/, backups, .env or other secrets. Enforce retention policies and least privilege for a real service.
- The optional model sends extracted text to the configured provider. Off by default; only enable with explicit permission for the material. The LLM candidate is schema checked and grounded but prompt injection and model error remain possible.
- File type, size, page and OCR time bounds reduce risks but do not replace sandboxed document parsing, malware checks and resource isolation. Production would require ongoing dependency scanning and patching.
- Human approval is an application state, not a bank transaction. No payments are executed. Anomaly model alerts are review signals, not evidence of wrongdoing. Blocking business findings cannot be bypassed by the normal approval endpoint.
- Production would require individual authentication, authorisation by role, approvals separation, tamper-evident audit, encryption, monitoring, redundancy, data handling review and evaluated extraction across representative documents.
