---
name: cluster-inventory
description: >
  List and inspect self-managed OpenShift clusters (OCP, SNO) through the
  Assisted Installer API. Read-only. Use when listing status, details, or
  events. NOT for creating or modifying clusters.
license: Apache-2.0
model: inherit
color: cyan
allowed-tools: list_clusters cluster_info cluster_events cluster_logs_download_url
metadata:
  mcp_servers:
    - openshift-self-managed
  mcp_tools:
    - list_clusters
    - cluster_info
    - cluster_events
    - cluster_logs_download_url
  environment_vars:
    - OFFLINE_TOKEN
  destructive: false
  categories:
    - cluster-management
    - monitoring
---

# cluster-inventory

**MCP-First Approach**: This skill uses tools from the `openshift-self-managed` server. MCP tools have **absolute priority**.

**CLI Tools Policy**:
- ✅ **ALWAYS use MCP tools** when available
- ⚠️ **Last resort only**: CLI commands (`oc`, `kubectl`) may be attempted if no MCP alternative exists
- ⚠️ **Assume unavailable**: CLI tools are likely not installed in the execution environment

List and inspect self-managed OpenShift clusters (OCP and SNO) through the Assisted Installer API.

## Prerequisites

**Required MCP Servers**: `openshift-self-managed`

**Required MCP Tools**:
- `list_clusters` - Lists clusters accessible through the Assisted Installer API
- `cluster_info` - Gets details for a cluster
- `cluster_events` - Gets events for a cluster
- `cluster_logs_download_url` - Gets a download URL for cluster logs

**Environment Variables**: `OFFLINE_TOKEN` - Red Hat authentication token

**Verification Steps**:
1. Verify `openshift-self-managed` is configured in `mcps.json`
2. Check `OFFLINE_TOKEN` is set: `test -n "$OFFLINE_TOKEN" && echo "✓" || echo "✗"`
3. If missing → Stop and report error with setup instructions

**Prerequisite Failure Handling**: If prerequisites fail, report the missing requirement and stop execution.

**Security**: Never display credential values.

## When to Use This Skill

**User phrases**:
- "List all clusters" / "Show my clusters" / "What clusters do I have?"
- "Show cluster status" / "What clusters are available?"
- "Get details of cluster [name]"
- "Show cluster events for diagnostics"

Use when:
- User wants cluster status or installation progress
- User needs detailed cluster info (version, config, hosts)
- User wants to inspect cluster events for troubleshooting

**Supported Cluster Types**: OCP and SNO (self-managed clusters)

**Managed clusters (ROSA, ARO, OSD) — not supported**:

If the user asks to list ROSA, ARO, OSD, "managed service" clusters, or "everything in my Red Hat account" including managed OpenShift:

1. Do **not** call `list_clusters` expecting OCM/managed results.
2. Reply that this plugin inventories **self-managed clusters only** (OCP and SNO) via Assisted Installer.
3. Direct them to https://console.redhat.com/openshift for ROSA/ARO/OSD.
4. If Assisted Installer returns no clusters, say there are no self-managed clusters in scope — do **not** suggest checking OCM or merging APIs.

Do NOT use when:
- Create cluster → Use `/cluster-creator` skill
- Modify cluster → Use cluster management skills
- Delete cluster → Use cluster deletion skill
- ROSA / ARO / OSD inventory → Out of scope (console link above)

---

## Filtering Capabilities

**Optional Filters** (apply when user requests):
- `cluster_type`: Filter by type - "all" (default), "self-managed", "ocp", "sno"
- `status_filter`: Filter by status - "all" (default), "ready", "installed", "installing", "error", "pending-for-input"
- `name_search`: Partial match on cluster name (case-insensitive)

**Examples**:
- "List only SNO clusters" → cluster_type="sno"
- "Show clusters in error state" → status_filter="error"
- "Find clusters with 'prod' in name" → name_search="prod"


**Performance Guidance**:
- **>20 clusters**: Display summary only, ask user before fetching detailed info for all
- **Parallel calls**: When fetching cluster_info for multiple clusters, limit to 5 concurrent calls
- **Large accounts**: Consider filtering by type or status to reduce output

## Output Formatting

**Summary Header** (always first):
```
📊 Found X cluster(s): Y installed ✅, Z installing ⏳, ...
```

**Single cluster (1)**: Detailed bullet list with all fields:
```
**Cluster: cluster-name**
- ID: full-uuid
- Status: ✅ ready
- Type: OCP or SNO
- Version: 4.21.5
- Platform: bare metal, vSphere, or another configured platform
```

**Multiple clusters (≥2)**: Table format with full cluster IDs:
```
| Name | ID | Status | Type | Version | Platform |
|------|----|--------|------|---------|----------|
| name | full-uuid | ✅ ready | OCP | 4.21.5 | bare metal |
```

**Status Icons**: ✅ ready/installed, ⏳ installing, ⚠️ pending-for-input, ❌ error

**Cluster Type Detection**:
- Use the cluster's Assisted Installer data to distinguish OCP from SNO.
- If the response does not provide enough information, report the type as unknown rather than inferring it.

**Sorting**: Sort by type (OCP, then SNO), then by creation date (newest first)

## Workflow

### Step 1: List All Clusters

**MCP Tool**: `list_clusters` from `openshift-self-managed` → Gets OCP and SNO clusters

**Parameters**: None (MCP tools have no parameters)

**Apply Filters** (post-processing after fetching results):
- If user specified `cluster_type`: Filter results to matching types
- If user specified `status_filter`: Filter results to matching statuses
- If user specified `name_search`: Filter results containing search string (case-insensitive)

**Expected Output**: List with name, ID, version, status, platform, and creation date when provided

**Display**:
1. Detect cluster type (see Output Formatting section)
2. Sort by type (OCP, then SNO), then date (newest first)
3. Display with the summary header and list/table format

**Error Handling**:
- Tool call fails → Verify OFFLINE_TOKEN and connectivity
- No clusters → Report "No clusters found"

### Step 2: Get Detailed Cluster Information (Optional)

Execute when user requests details for specific cluster.

**MCP Tool**: `cluster_info` from `openshift-self-managed`
**Parameters**: `cluster_id` - UUID from list_clusters

**Expected Output**: Cluster details (ID, version, status, network config, hosts/nodes)

**Error Handling**:
- Cluster not found → Verify cluster exists
- Permission denied → User lacks access

### Step 3: Get Diagnostics (Optional)

Use these tools for OCP/SNO cluster events and installation logs.

Execute when user requests events, troubleshoots errors, or needs installation logs.

#### 3a. Get Cluster Events

**MCP Tool**: `cluster_events` (from `openshift-self-managed`)
**Parameters**: `cluster_id` - UUID of self-managed cluster

**Expected Output**: Chronological events with timestamps, severity, messages

**When to use**:
- Diagnosing installation failures
- Understanding cluster state transitions
- Investigating validation errors

**Error Handling**:
- Cluster not found → Verify exists
- No events → Report no history yet
- Permission denied → User lacks access

#### 3b. Get Cluster Logs

**MCP Tool**: `cluster_logs_download_url` (from `openshift-self-managed`)
**Parameters**: `cluster_id` - UUID of self-managed cluster

**Expected Output**: Presigned download URL for logs bundle (installation, validation, host discovery, diagnostics)

**When to use**:
- Cluster status is "error"
- Events don't provide enough detail
- Deep troubleshooting needed

**Error Handling**:
- Cluster not found → Verify exists
- Logs unavailable → Too early in lifecycle
- URL generation fails → Cluster not ready

## Dependencies

### Required MCP Servers
- `openshift-self-managed` - Assisted Installer service for OCP/SNO

### Required MCP Tools
- `list_clusters` - Lists clusters through the Assisted Installer API
- `cluster_info` - Gets cluster details
- `cluster_events` - Gets cluster events
- `cluster_logs_download_url` - Gets a download URL for cluster logs

### Related Skills
- `/cluster-creator` - Create new clusters
- Future: cluster-installer, cluster-deletion

### Reference Documentation
- [troubleshooting.md](references/troubleshooting.md) - Cluster status and error diagnosis
- [PVC Capacity Planning](references/pvc-capacity-planning.md) - Consult when cluster storage details show high PVC usage or approaching capacity
- [Database Connection Management](references/database-connection-management.md) - Consult when cluster workloads include PostgreSQL with high connection usage
- **[Documentation Index](references/INDEX.md)** - Complete guide to all ocp-admin documentation (consult for topics not explicitly referenced above)

## Example Usage

### Example 1: List All Clusters

**User**: "List all my OpenShift clusters"

**Output**:
```
📊 Found 3 cluster(s): 1 ready ✅, 1 installing ⏳, 1 pending ⚠️

| Name | ID | Status | Type | Version | Platform |
|------|----|--------|------|---------|----------|
| prod-ocp | 762df996-acba-4a42-9fe9-edb0a8ec8bee | ⏳ installing | OCP | 4.21.0 | Bare metal |
| dev-ocp | a1b2c3d4-e5f6-4789-a0b1-c2d3e4f5a6b7 | ✅ ready | OCP | 4.20.5 | vSphere |
| edge-01 | 8e5d3e45-77c6-440b-9cfa-9f88187535c6 | ⚠️ pending-for-input | SNO | 4.21.0 | Self-managed |
```

### Example 2: List Single Cluster

**User**: "Show me my edge cluster"

**Output**:
```
📊 Found 1 cluster

**Cluster: edge-01**
- ID: 8e5d3e45-77c6-440b-9cfa-9f88187535c6
- Status: ⚠️ pending-for-input
- Type: SNO
- Version: 4.21.0
- Provider: Self-managed
- Region: -
```

### Example 3: Filter by Cluster Type

**User**: "List only SNO clusters"

**Output**:
```
📊 Found 1 SNO cluster: 1 pending ⚠️

| Name | ID | Status | Type | Version | Platform |
|------|----|--------|------|---------|----------|
| edge-01 | 8e5d3e45-77c6-440b-9cfa-9f88187535c6 | ⚠️ pending-for-input | SNO | 4.21.0 | Self-managed |
```

### Example 4: Get Cluster Details

**User**: "Show me details for prod-ocp"

**Output**:
```
**Cluster Details: prod-ocp**
- ID: 762df996-acba-4a42-9fe9-edb0a8ec8bee
- Version: 4.21.0
- Status: Installing (45% complete)
- Platform: Baremetal
- Hosts: 3/3 ready
- Network: API VIP configured, Ingress VIP configured
```

