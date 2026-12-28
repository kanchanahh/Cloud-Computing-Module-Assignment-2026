#!/bin/bash
# Runs once, when the server is first created. Log: /var/log/cloud-init-output.log
dnf install -y docker cronie
systemctl enable --now docker crond

# DuckDNS: point the free web name at this server now and after every reboot
if [ -n "${duckdns_domain}" ]; then
  cat > /usr/local/bin/duckdns.sh <<'SCRIPT'
#!/bin/bash
for i in 1 2 3 4 5; do
  curl -fsS "https://www.duckdns.org/update?domains=${duckdns_domain}&token=${duckdns_token}&ip=" | grep -q OK && exit 0
  sleep 10
done
exit 1
SCRIPT
  chmod 700 /usr/local/bin/duckdns.sh
  echo "@reboot root /usr/local/bin/duckdns.sh" > /etc/cron.d/duckdns
  /usr/local/bin/duckdns.sh
fi

# Settings passed to the app (readable by root only)
umask 077
cat > /etc/savings.env <<'ENV'
DB_HOST=${db_host}
DB_USER=${db_user}
DB_PASS=${db_pass}
DB_NAME=${db_name}
S3_BUCKET=${s3_bucket}
AWS_DEFAULT_REGION=${region}
ENV

# Get the image from ECR and start it (retries until the image is there)
registry=$(echo "${repo_url}" | cut -d/ -f1)
for i in $(seq 1 30); do
  aws ecr get-login-password --region ${region} | docker login --username AWS --password-stdin "$registry" \
    && docker pull ${repo_url}:latest && break
  sleep 20
done

docker run -d --name savings --restart always -p 80:5000 --env-file /etc/savings.env ${repo_url}:latest
