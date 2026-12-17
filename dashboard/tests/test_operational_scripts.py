import unittest
from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[2]


def read_script(name):
    return (APP_DIR / name).read_text(encoding="utf-8")


class RestoreScriptTests(unittest.TestCase):
    """Regressões do caminho de emergência que já causaram falso sucesso."""

    @classmethod
    def setUpClass(cls):
        cls.script = read_script("restore-db.sh")

    def test_selects_database_and_does_not_use_force(self):
        self.assertNotIn("--force", self.script)
        self.assertIn(
            'mysql --default-character-set=utf8mb4 --user=root "$TARGET_DB"',
            self.script,
        )

    def test_restarts_application_even_on_failure(self):
        self.assertIn("trap cleanup EXIT", self.script)
        self.assertIn("docker compose start web proxy", self.script)
        self.assertIn("rollback_from_safety", self.script)

    def test_supports_non_destructive_verification(self):
        self.assertIn("--verify-only", self.script)
        self.assertIn("TEMP_DB=", self.script)

    def test_health_check_handles_https_redirect(self):
        self.assertIn('"X-Forwarded-Proto": "https"', self.script)
        self.assertIn('"Host": os.environ.get("HEALTH_HOST"', self.script)

    def test_rejects_dumps_that_switch_database(self):
        self.assertIn("CREATE[[:space:]]+DATABASE", self.script)
        self.assertIn("USE|", self.script)


class BackupScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = read_script("backup-db.sh")

    def test_dump_includes_routines_triggers_and_events(self):
        for option in ("--routines", "--triggers", "--events"):
            self.assertIn(option, self.script)

    def test_backup_is_validated_before_publication(self):
        self.assertIn("age --decrypt", self.script)
        self.assertIn("gzip -t", self.script)

    def test_retention_is_not_duplicated_in_backup_script(self):
        self.assertNotIn("-mtime +30 -delete", self.script)


class BackupScheduleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cron = read_script("setup-backup-cron.sh")
        cls.setup = read_script("setup-backup.sh")

    def test_default_interval_is_daily(self):
        self.assertIn('INTERVAL_DAYS="${FINAPP_BACKUP_INTERVAL_DAYS:-1}"', self.cron)

    def test_interval_is_written_to_cron_environment(self):
        self.assertIn("FINAPP_BACKUP_INTERVAL_DAYS=$INTERVAL_DAYS", self.cron)

    def test_schedule_records_last_status(self):
        self.assertIn("last-status", self.cron)

    def test_setup_installs_single_schedule_and_cleanup(self):
        self.assertIn('bash "$APP_DIR/setup-backup-cron.sh"', self.setup)
        self.assertIn('bash "$APP_DIR/setup-backup-cleanup.sh"', self.setup)

    def test_setup_forces_first_backup(self):
        self.assertIn(
            "rm -f /var/lib/finapp-backup/last-run /var/lib/finapp-backup/last-status",
            self.cron,
        )


class SecurityConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = read_script("compose.yaml")
        cls.caddy = read_script("Caddyfile")
        cls.env_example = read_script(".env.example")

    def test_cache_table_is_created_before_start(self):
        self.assertIn("manage.py createcachetable", self.compose)
        self.assertLess(
            self.compose.index("createcachetable"),
            self.compose.index("manage.py migrate"),
        )

    def test_caddy_overwrites_forwarded_for(self):
        self.assertIn(
            "header_up X-Forwarded-For {http.request.remote.host}", self.caddy
        )

    def test_admin_is_disabled_by_default(self):
        self.assertIn("ENABLE_ADMIN=false", self.env_example)


class PruneScriptTests(unittest.TestCase):
    def test_prune_only_removes_unused_images(self):
        script = read_script("prune-docker.sh")
        self.assertIn("docker image prune -f", script)
        self.assertNotIn("image prune -a", script)
        self.assertNotIn("system prune", script)


if __name__ == "__main__":
    unittest.main()
