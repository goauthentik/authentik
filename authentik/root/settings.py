"""root settings for authentik"""

import importlib
from collections import OrderedDict
from pathlib import Path

from django.utils import http as utils_http
from django.utils.module_loading import import_string

from authentik import authentik_version
from authentik.lib.config import (
    CONFIG,
    DIRECT_DB_ALIAS,
    django_db_config,
    postgresql_direct_db_enabled,
)
from authentik.lib.logging import get_logger_config, structlog_configure
from authentik.lib.utils.time import timedelta_from_string
from authentik.stages.password import BACKEND_APP_PASSWORD, BACKEND_INBUILT, BACKEND_LDAP

BASE_DIR = Path(__file__).absolute().parent.parent.parent

DEBUG = CONFIG.get_bool("debug")
SECRET_KEY = CONFIG.get("secret_key")

INTERNAL_IPS = ["127.0.0.1"]
ALLOWED_HOSTS = ["*"]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CROSS_ORIGIN_OPENER_POLICY = None
LOGIN_URL = "authentik_flows:default-authentication"

# Custom user model
AUTH_USER_MODEL = "authentik_core.User"

CSRF_COOKIE_PATH = LANGUAGE_COOKIE_PATH = SESSION_COOKIE_PATH = CONFIG.get("web.path", "/")

CSRF_COOKIE_NAME = "authentik_csrf"
CSRF_HEADER_NAME = "HTTP_X_AUTHENTIK_CSRF"
LANGUAGE_COOKIE_NAME = "authentik_language"
SESSION_COOKIE_NAME = "authentik_session"
SESSION_COOKIE_DOMAIN = CONFIG.get("cookie_domain", None)
USER_SWITCHING_COOKIE_NAME = "authentik_user_switching"
USER_SWITCHING_COOKIE_AGE = timedelta_from_string(
    CONFIG.get("sessions.user_switching_age", "days=365")
).total_seconds()
APPEND_SLASH = False

AUTHENTICATION_BACKENDS = [
    BACKEND_INBUILT,
    BACKEND_APP_PASSWORD,
    BACKEND_LDAP,
    "guardian.backends.ObjectPermissionBackend",
]

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# Application definition
INSTALLED_APPS = [
    "authentik.commands.apps.AuthentikCommandsConfig",
    "django_dramatiq_postgres",
    "authentik.tasks.apps.AuthentikTasksConfig",
    "authentik.admin.apps.AuthentikAdminConfig",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.postgres",
    "psqlextra",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "django_prometheus",
    "django_countries",
    "pgactivity",
    "pglock",
    "channels",
    "django_channels_postgres",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "pgtrigger",
    "django_postgres_cache",
    "authentik.api.apps.AuthentikAPIConfig",
    "authentik.core.apps.AuthentikCoreConfig",
    "authentik.crypto.apps.AuthentikCryptoConfig",
    "authentik.endpoints.apps.AuthentikEndpointsConfig",
    "authentik.endpoints.connectors.agent.apps.AuthentikEndpointsConnectorAgentAppConfig",
    "authentik.events.apps.AuthentikEventsConfig",
    "authentik.admin.files.apps.AuthentikFilesConfig",
    "authentik.flows.apps.AuthentikFlowsConfig",
    "authentik.outposts.apps.AuthentikOutpostConfig",
    "authentik.policies.dummy.apps.AuthentikPolicyDummyConfig",
    "authentik.policies.event_matcher.apps.AuthentikPoliciesEventMatcherConfig",
    "authentik.policies.expiry.apps.AuthentikPolicyExpiryConfig",
    "authentik.policies.expression.apps.AuthentikPolicyExpressionConfig",
    "authentik.policies.geoip.apps.AuthentikPolicyGeoIPConfig",
    "authentik.policies.password.apps.AuthentikPoliciesPasswordConfig",
    "authentik.policies.reputation.apps.AuthentikPolicyReputationConfig",
    "authentik.policies.apps.AuthentikPoliciesConfig",
    "authentik.providers.ldap.apps.AuthentikProviderLDAPConfig",
    "authentik.providers.oauth2.apps.AuthentikProviderOAuth2Config",
    "authentik.providers.proxy.apps.AuthentikProviderProxyConfig",
    "authentik.providers.rac.apps.AuthentikProviderRAC",
    "authentik.providers.radius.apps.AuthentikProviderRadiusConfig",
    "authentik.providers.saml.apps.AuthentikProviderSAMLConfig",
    "authentik.providers.scim.apps.AuthentikProviderSCIMConfig",
    "authentik.rbac.apps.AuthentikRBACConfig",
    "authentik.recovery.apps.AuthentikRecoveryConfig",
    "authentik.sources.kerberos.apps.AuthentikSourceKerberosConfig",
    "authentik.sources.ldap.apps.AuthentikSourceLDAPConfig",
    "authentik.sources.oauth.apps.AuthentikSourceOAuthConfig",
    "authentik.sources.plex.apps.AuthentikSourcePlexConfig",
    "authentik.sources.saml.apps.AuthentikSourceSAMLConfig",
    "authentik.sources.scim.apps.AuthentikSourceSCIMConfig",
    "authentik.sources.telegram.apps.TelegramConfig",
    "authentik.stages.authenticator.apps.AuthentikStageAuthenticatorConfig",
    "authentik.stages.authenticator_duo.apps.AuthentikStageAuthenticatorDuoConfig",
    "authentik.stages.authenticator_email.apps.AuthentikStageAuthenticatorEmailConfig",
    "authentik.stages.authenticator_sms.apps.AuthentikStageAuthenticatorSMSConfig",
    "authentik.stages.authenticator_static.apps.AuthentikStageAuthenticatorStaticConfig",
    "authentik.stages.authenticator_totp.apps.AuthentikStageAuthenticatorTOTPConfig",
    "authentik.stages.authenticator_validate.apps.AuthentikStageAuthenticatorValidateConfig",
    "authentik.stages.authenticator_webauthn.apps.AuthentikStageAuthenticatorWebAuthnConfig",
    "authentik.stages.captcha.apps.AuthentikStageCaptchaConfig",
    "authentik.stages.consent.apps.AuthentikStageConsentConfig",
    "authentik.stages.deny.apps.AuthentikStageDenyConfig",
    "authentik.stages.dummy.apps.AuthentikStageDummyConfig",
    "authentik.stages.email.apps.AuthentikStageEmailConfig",
    "authentik.stages.identification.apps.AuthentikStageIdentificationConfig",
    "authentik.stages.invitation.apps.AuthentikStageInvitationConfig",
    "authentik.stages.password.apps.AuthentikStagePasswordConfig",
    "authentik.stages.prompt.apps.AuthentikStagePromptConfig",
    "authentik.stages.redirect.apps.AuthentikStageRedirectConfig",
    "authentik.stages.user_delete.apps.AuthentikStageUserDeleteConfig",
    "authentik.stages.user_login.apps.AuthentikStageUserLoginConfig",
    "authentik.stages.user_logout.apps.AuthentikStageUserLogoutConfig",
    "authentik.stages.user_write.apps.AuthentikStageUserWriteConfig",
    "authentik.tasks.schedules.apps.AuthentikTasksSchedulesConfig",
    # TODO: remove in 2027
    "authentik.tenants.apps.AuthentikTenantsConfig",
    "authentik.brands.apps.AuthentikBrandsConfig",
    "authentik.blueprints.apps.AuthentikBlueprintsConfig",
    "guardian",
]

GUARDIAN_GROUP_MODEL = "authentik_core.Group"
GUARDIAN_ROLE_MODEL = "authentik_rbac.Role"
GUARDIAN_GET_INIT_ANONYMOUS_USER = "authentik.core.models.get_init_anonymous_user"

SPECTACULAR_SETTINGS = {
    "TITLE": "authentik",
    "DESCRIPTION": "Making authentication simple.",
    "VERSION": authentik_version(),
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": "/api/v([0-9]+(beta)?)",
    "SCHEMA_PATH_PREFIX_TRIM": True,
    "SERVERS": [
        {
            "url": "/api/v3",
        },
    ],
    "CONTACT": {
        "email": "hello@goauthentik.io",
    },
    "AUTHENTICATION_WHITELIST": [
        "authentik.endpoints.connectors.agent.auth.AgentAuth",
        "authentik.endpoints.connectors.agent.auth.AgentEnrollmentAuth",
        "authentik.endpoints.connectors.agent.auth.DeviceAuthFedAuthentication",
        "authentik.api.authentication.TokenAuthentication",
    ],
    "LICENSE": {
        "name": "MIT",
        "url": "https://github.com/goauthentik/authentik/blob/main/LICENSE",
    },
    "ENUM_NAME_OVERRIDES": {
        "ActivityBasisEnum": "authentik.enterprise.lifecycle.expiration.models.ActivityBasis",
        "AppEnum": "authentik.lib.api.Apps",
        "ApplePSSOAuthenticationMethodEnum": (
            "authentik.endpoints.connectors.agent.models.ApplePSSOAuthenticationMethod"
        ),
        "ApplePSSOAuthenticationPolicyEnum": (
            "authentik.endpoints.connectors.agent.models.ApplePSSOAuthenticationPolicy"
        ),
        "ApplePSSOBiometricRequirementEnum": (
            "authentik.endpoints.connectors.agent.models.ApplePSSOBiometricRequirement"
        ),
        "AuthenticationEnum": "authentik.flows.models.FlowAuthenticationRequirement",
        "ClientTypeEnum": "authentik.providers.oauth2.models.ClientType",
        "ConsentModeEnum": "authentik.stages.consent.models.ConsentMode",
        "CountryCodeEnum": "django_countries.countries",
        "DeviceClassesEnum": "authentik.stages.authenticator_validate.models.DeviceClasses",
        "DeviceFactsOSFamily": "authentik.endpoints.facts.OSFamily",
        "EventActions": "authentik.events.models.EventAction",
        "FlowDesignationEnum": "authentik.flows.models.FlowDesignation",
        "FlowLayoutEnum": "authentik.flows.models.FlowLayout",
        "FlowMessageLevelEnum": "authentik.flows.challenge.FLOW_MESSAGE_LEVELS",
        "GrantTypeEnum": "authentik.providers.oauth2.models.GrantType",
        "LDAPAPIAccessMode": "authentik.providers.ldap.models.APIAccessMode",
        "ModelEnum": "authentik.lib.api.Models",
        "OffboardingActionEnum": (
            "authentik.enterprise.lifecycle.offboarding.models.OffboardingAction"
        ),
        "OffboardingStatusEnum": (
            "authentik.enterprise.lifecycle.offboarding.models.OffboardingStatus"
        ),
        "OutgoingSyncDeleteAction": "authentik.lib.sync.outgoing.models.OutgoingSyncDeleteAction",
        "PKCEMethodEnum": "authentik.sources.oauth.models.PKCEMethod",
        "PolicyEngineMode": "authentik.policies.models.PolicyEngineMode",
        "PromptTypeEnum": "authentik.stages.prompt.models.FieldTypes",
        "ProxyMode": "authentik.providers.proxy.models.ProxyMode",
        "RedirectURITypeEnum": "authentik.providers.oauth2.models.RedirectURIType",
        "RequestStatus": "authentik.enterprise.requests.models.RequestStatus",
        "SAMLBindingsEnum": "authentik.providers.saml.models.SAMLBindings",
        "SAMLLogoutMethods": "authentik.providers.saml.models.SAMLLogoutMethods",
        "SAMLNameIDPolicyEnum": "authentik.sources.saml.models.SAMLNameIDPolicy",
        "SCIMAuthenticationModeEnum": "authentik.providers.scim.models.SCIMAuthenticationMode",
        "StageModeEnum": "authentik.endpoints.models.StageMode",
        "TaskAggregatedStatusEnum": "authentik.tasks.models.TaskStatus",
        "TaskStatusEnum": "django_dramatiq_postgres.models.TaskState",
        "TransportModeEnum": "authentik.events.models.TransportMode",
        "UserTypeEnum": "authentik.core.models.UserTypes",
        "UserVerificationEnum": "authentik.stages.authenticator_webauthn.models.UserVerification",
        "WebAuthnHintEnum": "authentik.stages.authenticator_webauthn.models.WebAuthnHint",
        "WSFedSAMLVersionEnum": (
            "authentik.enterprise.providers.ws_federation.models.WSFederationSAMLVersion"
        ),
    },
    "ENUM_ADD_EXPLICIT_BLANK_NULL_CHOICE": False,
    "ENUM_GENERATE_CHOICE_DESCRIPTION": False,
    "PREPROCESSING_HOOKS": [
        "authentik.api.v3.schema.cleanup.preprocess_schema_exclude_non_api",
    ],
    "POSTPROCESSING_HOOKS": [
        "authentik.api.v3.schema.response.postprocess_schema_register",
        "authentik.api.v3.schema.response.postprocess_schema_responses",
        "authentik.api.v3.schema.query.postprocess_schema_query_params",
        "authentik.api.v3.schema.cleanup.postprocess_schema_remove_unused",
        "authentik.api.v3.schema.search.postprocess_schema_search_autocomplete",
        "authentik.api.v3.schema.enum.postprocess_schema_enums",
    ],
}

REST_FRAMEWORK = {
    "DEFAULT_PAGINATION_CLASS": "authentik.api.pagination.Pagination",
    "DEFAULT_FILTER_BACKENDS": [
        "authentik.api.search.ql.QLSearch",
        "authentik.rbac.filters.ObjectFilter",
        "django_filters.rest_framework.DjangoFilterBackend",
        "authentik.api.ordering.NullsAwareOrderingFilter",
    ],
    "DEFAULT_PERMISSION_CLASSES": ("authentik.rbac.permissions.ObjectPermissions",),
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "authentik.api.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_RENDERER_CLASSES": [
        "authentik.api.renderers.MsgspecJSONRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "authentik.api.parsers.MsgspecJSONParser",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    "DEFAULT_THROTTLE_CLASSES": ["authentik.api.throttle.LocalAnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        "anon": CONFIG.get("throttle.default"),
    },
}


CACHES = {
    "default": {
        "BACKEND": "django_postgres_cache.backend.DatabaseCache",
        "KEY_FUNCTION": "authentik.root.cache.make_key",
        "REVERSE_KEY_FUNCTION": "authentik.root.cache.reverse_key",
    },
    # In-process cache for DRF throttle counters. Per-worker rather than
    # cluster-wide, so the per-IP ceiling is ``throttle.default`` × (pods × workers)
    "throttle": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "authentik-throttle",
        "OPTIONS": {
            "MAX_ENTRIES": 10000,
        },
    },
}
SESSION_ENGINE = "authentik.core.sessions"
# Configured via custom SessionMiddleware
# SESSION_COOKIE_SAMESITE = "None"
# SESSION_COOKIE_SECURE = True
SESSION_COOKIE_AGE = timedelta_from_string(
    CONFIG.get("sessions.unauthenticated_age", "days=1")
).total_seconds()
SESSION_EXPIRE_AT_BROWSER_CLOSE = True

MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

MIDDLEWARE_FIRST = [
    "authentik.root.middleware.LivenessMiddleware",
    "django_prometheus.middleware.PrometheusBeforeMiddleware",
]
MIDDLEWARE = [
    "authentik.root.middleware.LoggingMiddleware",
    "authentik.root.middleware.ClientIPMiddleware",
    "authentik.stages.user_login.middleware.BoundSessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "authentik.core.middleware.AuthenticationMiddleware",
    "authentik.core.middleware.RequestIDMiddleware",
    "authentik.brands.middleware.BrandMiddleware",
    "authentik.events.middleware.AuditMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "authentik.root.middleware.CsrfViewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "authentik.core.middleware.ImpersonateMiddleware",
    "authentik.core.middleware.LocaleOverrideMiddleware",
    "authentik.rbac.middleware.InitialPermissionsMiddleware",
    "authentik.rbac.middleware.AlterResponseMiddleware",
]
MIDDLEWARE_LAST = [
    "django_prometheus.middleware.PrometheusAfterMiddleware",
]

ROOT_URLCONF = "authentik.root.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [CONFIG.get("email.template_dir")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "authentik.brands.utils.context_processor",
            ],
        },
    },
]

ASGI_APPLICATION = "authentik.root.asgi.application"


# Database
# https://docs.djangoproject.com/en/2.1/ref/settings/#databases

# Custom overrides for database backends
# The tree looks like this:
# psqlextra backend
#   -> authentik custom backend
#     -> django_prometheus backend
#       -> django built-in backend
POSTGRES_EXTRA_DB_BACKEND_BASE = "authentik.root.db"
DATABASES = django_db_config()

DATABASE_ROUTERS = ("authentik.root.db.router.FailoverRouter",)

# We don't use HStore
POSTGRES_EXTRA_AUTO_EXTENSION_SET_UP = False

# When a direct endpoint is configured (postgresql.direct.*), route the
# Channels Postgres layer through it — its LISTEN connection can't tolerate
# a transaction pooler swapping the backend.
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "django_channels_postgres.layer.PostgresChannelLayer",
        "CONFIG": ({"using": DIRECT_DB_ALIAS} if postgresql_direct_db_enabled(CONFIG) else {}),
    },
}

# Email
# These values should never actually be used, emails are only sent from email stages, which
# loads the config directly from CONFIG
# See authentik/stages/email/models.py, line 105
EMAIL_HOST = CONFIG.get("email.host")
EMAIL_PORT = CONFIG.get_int("email.port")
EMAIL_HOST_USER = CONFIG.get("email.username")
EMAIL_HOST_PASSWORD = CONFIG.get("email.password")
EMAIL_USE_TLS = CONFIG.get_bool("email.use_tls", False)
EMAIL_USE_SSL = CONFIG.get_bool("email.use_ssl", False)
EMAIL_TIMEOUT = CONFIG.get_int("email.timeout")
DEFAULT_FROM_EMAIL = CONFIG.get("email.from")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_SUBJECT_PREFIX = "[authentik] "

# The first hasher is used for new passwords. The rest remain available so existing
# hashes still verify.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]
# Keep in sync with `authentik.lib.validators.PasswordHashValidator.current_parameters`
PASSWORD_HASHERS_IMPORT_ALLOWED = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

# Password validation
# https://docs.djangoproject.com/en/2.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Internationalization
# https://docs.djangoproject.com/en/2.1/topics/i18n/

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True

LOCALE_PATHS = ["./locale"]


# Tests

TEST = False
TEST_RUNNER = "authentik.root.test_runner.PytestTestRunner"


# Dramatiq

DRAMATIQ = {
    "channel_prefix": "authentik",
    "task_model": "authentik.tasks.models.Task",
    # Route the broker's LISTEN connection and advisory-lock connection through
    # the direct endpoint when configured. ORM queries continue via db_alias=default.
    "broker_kwargs": (
        {"direct_db_alias": DIRECT_DB_ALIAS} if postgresql_direct_db_enabled(CONFIG) else {}
    ),
    "task_purge_interval": timedelta_from_string(
        CONFIG.get("worker.task_purge_interval")
    ).total_seconds(),
    "task_expiration": timedelta_from_string(CONFIG.get("worker.task_expiration")).total_seconds(),
    "autodiscovery": {
        "enabled": True,
        "setup_module": "authentik.tasks.setup",
        "apps_prefix": "authentik",
    },
    "worker": {
        "processes": CONFIG.get_int("worker.processes", 2),
        "threads": CONFIG.get_int("worker.threads", 1),
        "consumer_listen_timeout": timedelta_from_string(
            CONFIG.get("worker.consumer_listen_timeout")
        ).total_seconds(),
        "watch_folder": BASE_DIR / "authentik",
    },
    "scheduler_class": "authentik.tasks.schedules.scheduler.Scheduler",
    "schedule_model": "authentik.tasks.schedules.models.Schedule",
    "scheduler_interval": timedelta_from_string(
        CONFIG.get("worker.scheduler_interval")
    ).total_seconds(),
    "middlewares": (
        ("django_dramatiq_postgres.middleware.FullyQualifiedActorName", {}),
        ("django_dramatiq_postgres.middleware.DbConnectionMiddleware", {}),
        ("django_dramatiq_postgres.middleware.TaskStateBeforeMiddleware", {}),
        ("dramatiq.middleware.age_limit.AgeLimit", {}),
        (
            "dramatiq.middleware.time_limit.TimeLimit",
            {
                "time_limit": timedelta_from_string(
                    CONFIG.get("worker.task_default_time_limit")
                ).total_seconds()
                * 1000
            },
        ),
        ("dramatiq.middleware.shutdown.ShutdownNotifications", {}),
        ("dramatiq.middleware.callbacks.Callbacks", {}),
        ("dramatiq.middleware.pipelines.Pipelines", {}),
        (
            "dramatiq.middleware.retries.Retries",
            {
                "max_retries": CONFIG.get_int("worker.task_max_retries") if not TEST else 0,
                "max_backoff": 60 * 60 * 1000,  # 1 hour
            },
        ),
        ("dramatiq.results.middleware.Results", {"store_results": True}),
        ("authentik.tasks.middleware.StartupSignalsMiddleware", {}),
        ("authentik.tasks.middleware.CurrentTask", {}),
        ("authentik.tasks.middleware.ModelDataMiddleware", {}),
        ("authentik.tasks.middleware.TaskLogMiddleware", {}),
        ("authentik.tasks.middleware.LoggingMiddleware", {}),
        ("authentik.tasks.middleware.DescriptionMiddleware", {}),
        (
            "authentik.tasks.middleware.MetricsMiddleware",
            {
                "prefix": "authentik",
            },
        ),
        ("django_dramatiq_postgres.middleware.TaskStateAfterMiddleware", {}),
    ),
    "test": TEST,
}


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/2.1/howto/static-files/

STATICFILES_DIRS = [BASE_DIR / Path("web")]
STATIC_URL = CONFIG.get("web.path", "/") + "static/"

STORAGES = {
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

# Django 5.2.8 and CVE-2025-64458 added a strong enforcement of 2048 characters
# as the maximum for a URL to redirect to, mostly for running on Windows.
# However, our URLs can easily exceed that with OAuth/SAML Query parameters or hash values.
# 8192 should cover most cases.
utils_http.MAX_URL_LENGTH = utils_http.MAX_URL_LENGTH * 4

structlog_configure()
LOGGING = get_logger_config()


_DISALLOWED_ITEMS = [
    "INSTALLED_APPS",
    "MIDDLEWARE_FIRST",
    "MIDDLEWARE",
    "MIDDLEWARE_LAST",
    "AUTHENTICATION_BACKENDS",
    "SPECTACULAR_SETTINGS",
    "REST_FRAMEWORK",
]

SILENCED_SYSTEM_CHECKS = [
    # We use our own subclass of django.middleware.csrf.CsrfViewMiddleware
    "security.W003",
    # We don't set SESSION_COOKIE_SECURE since we use a custom SessionMiddleware subclass
    "security.W010",
    # HSTS: This is configured in reverse proxies/the go proxy, not in django
    "security.W004",
    # https redirect: This is configured in reverse proxies/the go proxy, not in django
    "security.W008",
]


def subtract_list(a: list, b: list) -> list:
    return [item for item in a if item not in b]


def _filter_and_update(apps: list[str]) -> None:
    for _app in set(apps):
        if not _app.startswith("authentik"):
            continue
        _update_settings(f"{import_string(_app).name}.settings")


def _update_settings(module_path: str) -> None:
    try:
        settings_module = importlib.import_module(module_path)
        CONFIG.log("debug", "Loaded app settings", path=module_path)

        new_apps = subtract_list(getattr(settings_module, "INSTALLED_APPS", []), INSTALLED_APPS)
        INSTALLED_APPS.extend(new_apps)
        _filter_and_update(new_apps)

        MIDDLEWARE_FIRST.extend(getattr(settings_module, "MIDDLEWARE_FIRST", []))
        MIDDLEWARE.extend(getattr(settings_module, "MIDDLEWARE", []))

        AUTHENTICATION_BACKENDS.extend(getattr(settings_module, "AUTHENTICATION_BACKENDS", []))
        SPECTACULAR_SETTINGS.update(getattr(settings_module, "SPECTACULAR_SETTINGS", {}))
        REST_FRAMEWORK.update(getattr(settings_module, "REST_FRAMEWORK", {}))

        for _attr in dir(settings_module):
            if not _attr.startswith("__") and _attr not in _DISALLOWED_ITEMS:
                globals()[_attr] = getattr(settings_module, _attr)
    except ImportError:
        pass


# Attempt to load enterprise app, if available
try:
    importlib.import_module("authentik.enterprise.apps")
    CONFIG.log("info", "Enabled authentik enterprise")
    INSTALLED_APPS.insert(
        INSTALLED_APPS.index("authentik.events.apps.AuthentikEventsConfig"),
        "authentik.enterprise.apps.AuthentikEnterpriseConfig",
    )
except ImportError:
    pass

if DEBUG:
    INSTALLED_APPS.insert(INSTALLED_APPS.index("django.contrib.staticfiles"), "daphne")
    INSTALLED_APPS.append("django_migration_linter")
    from xmlsec import enable_debug_trace

    enable_debug_trace(True)


CONFIG.log("info", "Booting authentik", version=authentik_version())

# Load subapps's settings
_filter_and_update(INSTALLED_APPS)
_update_settings("data.user_settings")

MIDDLEWARE = list(OrderedDict.fromkeys(MIDDLEWARE_FIRST + MIDDLEWARE + MIDDLEWARE_LAST))

# Error-reporting tracers (OpenTelemetry, Sentry) are initialized from
# AuthentikCoreConfig.ready(), since it needs to run after Django settings have fully
# loaded (see authentik/core/apps.py)
