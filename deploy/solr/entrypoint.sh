#!/usr/bin/env bash
set -euo pipefail

chown -R solr:solr /var/solr

SOLR_REQUIRE_AUTH="${SOLR_REQUIRE_AUTH:-true}"
SOLR_ADMIN_USER="${SOLR_ADMIN_USER:-skilldrift_admin}"
SOLR_ADMIN_PASSWORD="${SOLR_ADMIN_PASSWORD:-}"
SOLR_QUERY_USER="${SOLR_QUERY_USER:-skilldrift_query}"
SOLR_QUERY_PASSWORD="${SOLR_QUERY_PASSWORD:-}"

if [[ "${SOLR_REQUIRE_AUTH}" == "true" ]]; then
  if [[ -z "${SOLR_ADMIN_PASSWORD}" || -z "${SOLR_QUERY_PASSWORD}" ]]; then
    echo "ERROR: SOLR_ADMIN_PASSWORD and SOLR_QUERY_PASSWORD are required when SOLR_REQUIRE_AUTH=true." >&2
    exit 1
  fi

  # Generate Solr BasicAuth salted double-SHA256 hashes using Java (guaranteed in solr:9.8).
  hash_solr_password() {
    local tmp_java
    tmp_java="$(mktemp /tmp/SolrHashXXXXXX.java)"
    cat > "${tmp_java}" <<'JAVA'
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Base64;
public class SolrHash {
  public static void main(String[] args) throws Exception {
    byte[] salt = new byte[32];
    new SecureRandom().nextBytes(salt);
    MessageDigest md = MessageDigest.getInstance("SHA-256");
    md.update(salt);
    md.update(args[0].getBytes(StandardCharsets.UTF_8));
    byte[] first = md.digest();
    md.reset();
    byte[] second = md.digest(first);
    Base64.Encoder enc = Base64.getEncoder();
    System.out.println(enc.encodeToString(second) + " " + enc.encodeToString(salt));
  }
}
JAVA
    local result
    result="$(java "${tmp_java}" "$1")"
    rm -f "${tmp_java}"
    echo "${result}"
  }

  ADMIN_HASH="$(hash_solr_password "${SOLR_ADMIN_PASSWORD}")"
  QUERY_HASH="$(hash_solr_password "${SOLR_QUERY_PASSWORD}")"

  mkdir -p /var/solr/data
  cat > /var/solr/data/security.json <<EOF
{
  "authentication": {
    "blockUnknown": true,
    "class": "solr.BasicAuthPlugin",
    "credentials": {
      "${SOLR_ADMIN_USER}": "${ADMIN_HASH}",
      "${SOLR_QUERY_USER}": "${QUERY_HASH}"
    },
    "realm": "SkillDrift Solr",
    "forwardCredentials": false
  },
  "authorization": {
    "class": "solr.RuleBasedAuthorizationPlugin",
    "permissions": [
      { "name": "read", "role": ["query", "admin"] },
      { "name": "update", "role": "admin" },
      { "name": "security-edit", "role": "admin" },
      { "name": "all", "role": "admin" }
    ],
    "user-role": {
      "${SOLR_ADMIN_USER}": "admin",
      "${SOLR_QUERY_USER}": "query"
    }
  }
}
EOF
  chown solr:solr /var/solr/data/security.json
  chmod 600 /var/solr/data/security.json
fi

exec gosu solr:solr solr-precreate jobs_core
