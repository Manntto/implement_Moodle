#!/bin/bash
# TODO: Ajuste COMPOSE_VERSION se precisar de uma versao mais recente do Docker Compose
#
# Executado pelo cloud-init no primeiro boot da EC2 (como root).
# Constroi o Moodle a partir do docker/Dockerfile do proprio projeto e conecta
# no RDS PostgreSQL. Variaveis com chaves sao preenchidas pelo templatefile()
# do Terraform; variaveis do shell usam $NOME sem chaves para nao conflitar.
set -euo pipefail

LOG=/var/log/user-data.log
exec >> $LOG 2>&1
echo "[user-data] $(date) - Iniciando configuracao da EC2..."

# =============================================================================
# 1. Swap de 2 GB: a t3.micro tem 1 GB de RAM, pouco para compilar as
#    extensoes PHP do Dockerfile e rodar o instalador do Moodle
# =============================================================================
if [ ! -f /swapfile ]; then
  echo "[user-data] Criando swap de 2 GB..."
  dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo "/swapfile swap swap defaults 0 0" >> /etc/fstab
fi

# =============================================================================
# 2. Docker Engine, Git e Docker Compose v2 (versao fixa)
# =============================================================================
echo "[user-data] Instalando Docker e Git..."
dnf install -y docker git
systemctl enable --now docker
usermod -aG docker ec2-user

COMPOSE_VERSION="v2.29.7"
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL "https://github.com/docker/compose/releases/download/$COMPOSE_VERSION/docker-compose-linux-x86_64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
echo "[user-data] $(docker compose version)"

# =============================================================================
# 3. Clonar o projeto e construir a imagem a partir do docker/Dockerfile
# =============================================================================
APP_DIR=/opt/moodle
mkdir -p $APP_DIR
if [ ! -d $APP_DIR/app/.git ]; then
  git clone --depth 1 --branch "${repo_ref}" "${repo_url}" $APP_DIR/app
fi
echo "[user-data] Commit usado no build: $(git -C $APP_DIR/app rev-parse --short HEAD)"

echo "[user-data] Construindo a imagem moodle-app a partir de docker/Dockerfile (10 a 15 min na t3.micro)..."
docker build -t moodle-app:latest $APP_DIR/app/docker

# =============================================================================
# 4. .env com os dados do RDS (vindos dos outputs do modulo database)
# =============================================================================
IMDS_TOKEN=$(curl -fsS -X PUT "http://169.254.169.254/latest/api/token" \
  -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
PUBLIC_DNS=$(curl -fsS -H "X-aws-ec2-metadata-token: $IMDS_TOKEN" \
  "http://169.254.169.254/latest/meta-data/public-hostname")

umask 077
# Heredoc com aspas: senhas com "$" nao sao expandidas pelo shell
cat > $APP_DIR/.env << 'ENVFILE'
MOODLE_DATABASE_TYPE=pgsql
MOODLE_DATABASE_HOST=${db_host}
MOODLE_DATABASE_PORT_NUMBER=${db_port}
MOODLE_DATABASE_NAME=${db_name}
MOODLE_DATABASE_USER=${db_user}
MOODLE_DATABASE_PASSWORD=${db_password}
MOODLE_USERNAME=admin
MOODLE_PASSWORD=${moodle_admin_password}
MOODLE_SITE_NAME=Moodle Challenge AWS
# O RDS PostgreSQL 15 exige conexao com SSL (rds.force_ssl=1)
PGSSLMODE=require
ENVFILE
echo "MOODLE_SITE_URL=http://$PUBLIC_DNS" >> $APP_DIR/.env
umask 022

# =============================================================================
# 5. docker-compose da EC2: so o servico moodle, porque o banco e o RDS
# =============================================================================
cat > $APP_DIR/docker-compose.yml << 'COMPOSEFILE'
services:
  moodle:
    image: moodle-app:latest
    restart: unless-stopped
    ports:
      - "80:80"
    env_file:
      - .env
    volumes:
      - moodle_data:/var/moodledata
volumes:
  moodle_data:
COMPOSEFILE

cd $APP_DIR
docker compose up -d

# =============================================================================
# 6. Instalar o schema do Moodle no RDS (so na primeira vez)
# =============================================================================
echo "[user-data] Aguardando o config.php ser gerado pelo entrypoint..."
for _ in $(seq 1 30); do
  docker compose exec -T moodle test -f /var/www/html/config.php && break
  sleep 5
done

echo "[user-data] Instalando o banco do Moodle (5 a 10 min na t3.micro)..."
if docker compose exec -T -u www-data moodle sh -c 'php /var/www/html/admin/cli/install_database.php \
    --agree-license --lang=en --adminuser="$MOODLE_USERNAME" --adminpass="$MOODLE_PASSWORD" \
    --adminemail=admin@example.com --fullname="$MOODLE_SITE_NAME" --shortname=moodle'; then
  echo "[user-data] Banco do Moodle instalado."
else
  echo "[user-data] install_database.php terminou com erro (normal se o banco ja estava instalado)."
fi

echo "[user-data] $(date) - Moodle disponivel em http://$PUBLIC_DNS"
