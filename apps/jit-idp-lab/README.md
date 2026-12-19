# EGL-210 private Keycloak lab

This app is discovered by the homelab ApplicationSet from
`apps/jit-idp-lab/envs/homelab`. Argo CD is the only creator of its
Kubernetes resources. Do not apply these manifests with kubectl.

The namespace is dedicated to a single Keycloak replica and its own
PostgreSQL StatefulSet. Services are ClusterIP only. The default deny
policies precede the workloads. PostgreSQL uses a retained, encrypted
Longhorn PVC with a namespace-local SOPS delivered LUKS key. The existing
`app-state-daily` Longhorn backup job is selected for that PVC. Check
that a new backup completes and can restore to fresh isolated storage
before relying on it for recovery.

The user-free F22 import is copied from
`kepler-ai-systems/jit-access@b704275682e738933e700c4541ae9b0839797d67`,
`docs/interop/local/f22-realm.json`, SHA-256
`47e18758bee2bac3d527fab3ed051870e2cfeb95f1b4ee68f59b50d823b4dd00`.
Import runs only on initial realm creation. Do not reset a persistent
realm to reconcile drift.

## Local access

Use the verified personal `admin@homelab` context and trusted local
kubeconfig. Open a loopback-only tunnel:

```sh
kubectl --context admin@homelab -n jit-idp-lab port-forward --address 127.0.0.1 service/keycloak 8443:8443
```

For command-line probes, resolve `idp.jit-lab.home.arpa` to loopback
locally with `curl --resolve idp.jit-lab.home.arpa:8443:127.0.0.1`
and verify against the namespace's private CA certificate. Keep the
management port off the Service. If needed, forward port 9000 directly
from the dedicated Deployment for private HTTPS health checks. No public
DNS, ingress, proxy, or external listener is part of this app.

## First import and durable operation

The initial GitOps revision carries a SOPS encrypted bootstrap admin
credential and mounts the user-free realm read-only. After verifying
import and securing private administration, submit a reviewed follow-up
revision that removes the bootstrap environment references, import
argument, import mount, and bootstrap Secret template. Delete the
temporary bootstrap administrator only after a replacement private
administrator works, then verify the retired account cannot log in.
Keep the realm and database intact.

Independently provision the SHA-256 TLS leaf DER pin and raw Ed25519
public-key pin from trusted operator material. Check the full ADR-024
contract, synthetic password and TOTP login, UserInfo `readers` group,
and persistence across Keycloak and PostgreSQL restarts. A control login
does not establish JIT Access F22 support. Never publish credentials,
codes, tokens, private addresses, kubeconfig, or private keys.

On failure, stop tests and tunnels. Change this app's Keycloak replicas
to zero through GitOps after confirming ownership. Preserve the database,
PVC, backup and namespace. Do not delete resources or restore a database
schema blindly.
