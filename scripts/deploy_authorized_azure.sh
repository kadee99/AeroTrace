#!/usr/bin/env bash
# Run only from the subscription owner's Azure Cloud Shell (Bash).
# Requires a tested, published immutable GHCR tag and explicit acceptance of storage charges against student credits.
set -euo pipefail
set +x
umask 077
if [[ $# != 2 || "$2" != "--confirm-storage" || ! "$1" =~ ^ghcr\.io/kadee99/aerotrace:azure-[0-9a-f]{40}$ ]]; then
  echo "Usage: bash deploy_authorized_azure.sh ghcr.io/kadee99/aerotrace:azure-COMMIT --confirm-storage" >&2
  exit 2
fi
image="$1"
rg=aerotrace-rg
app=aerotrace
environment=aerotrace-env
region=uaenorth
origin=https://aerotrace.jollygrass-3285578d.uaenorth.azurecontainerapps.io
share=contributions
mount=aerotrace-contributions
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
account=$(az account show --query name -o tsv)
[[ "$account" == "Azure for Students" ]] || { echo "Wrong subscription; select Azure for Students." >&2; exit 1; }
az containerapp show -g "$rg" -n "$app" -o json > "$tmp/current.json"
python - "$tmp/current.json" <<'PY'
import json,sys
app=json.load(open(sys.argv[1]))
assert app["location"].lower().replace(" ","") == "uaenorth"
p=app["properties"]
assert p["configuration"]["ingress"]["fqdn"] == "aerotrace.jollygrass-3285578d.uaenorth.azurecontainerapps.io"
assert p["configuration"]["activeRevisionsMode"].lower() == "single"
assert len(p["template"]["containers"]) == 1
assert not p["template"].get("volumes"), "Existing volumes: review manually; do not overwrite live contributions"
PY
# Verify the package manifest is actually published before provisioning anything.
tag="${image##*:}"
regtoken=$(curl -fsS 'https://ghcr.io/token?service=ghcr.io&scope=repository:kadee99/aerotrace:pull' | python -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -fsS -o /dev/null -H "Authorization: Bearer $regtoken" -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json' "https://ghcr.io/v2/kadee99/aerotrace/manifests/$tag"
unset regtoken
sub=$(az account show --query id -o tsv)
storage="aerotrace$(printf '%s' "$sub" | sha256sum | cut -c1-12)"
echo "Provisioning small Standard_LRS Azure Files share in UAE North; this can consume student credits."
az storage account create -g "$rg" -n "$storage" -l "$region" --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 --https-only true --allow-blob-public-access false --allow-shared-key-access true --only-show-errors -o none
az storage share-rm create -g "$rg" --storage-account "$storage" --name "$share" --quota 1 --enabled-protocols SMB --access-tier TransactionOptimized --only-show-errors -o none
key=$(az storage account keys list -g "$rg" -n "$storage" --query '[0].value' -o tsv)
az containerapp env storage set -g "$rg" -n "$environment" --storage-name "$mount" --azure-file-account-name "$storage" --azure-file-account-key "$key" --azure-file-share-name "$share" --access-mode ReadWrite --only-show-errors -o none
unset key
code=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
az containerapp secret set -g "$rg" -n "$app" --secrets "contributor-code=$code" --only-show-errors -o none
az containerapp show -g "$rg" -n "$app" -o json > "$tmp/current.json"
# JSON is valid YAML. Remove the exported secret section so the existing secret is retained.
python - "$tmp/current.json" "$tmp/revision.yaml" "$image" "$origin" "$mount" <<'PY'
import json,sys
src,dst,image,origin,mount=sys.argv[1:]
app=json.load(open(src))
p=app["properties"]
config=p["configuration"]
config.pop("secrets",None)
template=p["template"]
container=template["containers"][0]
container["image"]=image
env=[x for x in (container.get("env") or []) if x["name"] not in {"AEROTRACE_SUBMISSION_CODE","AEROTRACE_SUBMISSION_ORIGIN","AEROTRACE_LOCAL_WRITES","AEROTRACE_DELTA_DIR"}]
env.extend([
 {"name":"AEROTRACE_SUBMISSION_CODE","secretRef":"contributor-code"},
 {"name":"AEROTRACE_SUBMISSION_ORIGIN","value":origin},
 {"name":"AEROTRACE_DELTA_DIR","value":"/state/delta"}
])
container["env"]=env
container["volumeMounts"]=[{"volumeName":"contributions","mountPath":"/state/delta"}]
template["volumes"]=[{"name":"contributions","storageType":"AzureFile","storageName":mount,
                      "mountOptions":"uid=10001,gid=10001,dir_mode=0770,file_mode=0660"}]
template["revisionSuffix"]=""
template.setdefault("scale",{})["maxReplicas"]=1
template["scale"]["minReplicas"]=0
# Preserve existing resource limits and ingress configuration.
result={"name":app["name"],"location":app["location"],"properties":{"configuration":config,"template":template}}
json.dump(result,open(dst,"w"),indent=2)
PY
# Save the generated code locally in the private Cloud Shell session so deployment failures do not lose it.
printf '\nPRIVATE CONTRIBUTOR CODE (save securely; do not paste into chat):\n%s\n\n' "$code"
az containerapp update -g "$rg" -n "$app" --yaml "$tmp/revision.yaml" --only-show-errors --query '{provisioning:properties.provisioningState,latest:properties.latestRevisionName}' -o json
echo "Checking the active HTTPS app (no report will be inserted)."
for n in $(seq 1 60); do
  if curl -fsS --max-time 30 "$origin/api/submission/access" | python -c 'import json,sys; assert json.load(sys.stdin)["mode"] == "code"' 2>/dev/null; then break; fi
  sleep 5
  if [[ "$n" == 60 ]]; then echo "Authorized revision is not ready; inspect Azure revision logs." >&2; exit 1; fi
done
# Check the real access gate without putting code or token in output.
export AEROTRACE_DEPLOY_CODE="$code" AEROTRACE_DEPLOY_ORIGIN="$origin"
python - <<'PY'
import json,os,urllib.request,urllib.error
origin=os.environ["AEROTRACE_DEPLOY_ORIGIN"]
code=os.environ["AEROTRACE_DEPLOY_CODE"]
def req(path,method="GET",headers=None,data=None):
    request=urllib.request.Request(origin+path,data=data,headers=headers or {},method=method)
    try:
        with urllib.request.urlopen(request,timeout=45) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, {}
assert req("/api/stats")[1]["document_count"] == 47723
assert req("/api/documents","POST",data=b"{}")[0] == 403
assert req("/api/submission/unlock","POST",{"X-Submission-Code":"wrong"})[0] == 403
status,session=req("/api/submission/unlock","POST",{"X-Submission-Code":code})
assert status == 200
assert req("/api/documents","POST",{"Authorization":"Bearer "+session["token"],"Content-Type":"application/json"},b"{}")[0] == 422
print("LIVE: corpus ready, anonymous writes denied, wrong code denied, valid code accepted by protected route.")
print("No report inserted. Actual Azure Files indexing and restart persistence still require an authorized demonstration.")
PY
unset AEROTRACE_DEPLOY_CODE AEROTRACE_DEPLOY_ORIGIN code
echo "Public URL: $origin"
