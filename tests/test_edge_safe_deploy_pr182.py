"""Edge-safe deployment template tests for PR #182."""

from __future__ import annotations

import pathlib

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


class _ComposeSafeLoader(yaml.SafeLoader):
    """SafeLoader subclass that accepts Docker Compose v2 !reset / !override tags."""


def _compose_tag_constructor(loader: yaml.SafeLoader, node: yaml.Node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    return loader.construct_scalar(node)


_ComposeSafeLoader.add_constructor("!reset", _compose_tag_constructor)
_ComposeSafeLoader.add_constructor("!override", _compose_tag_constructor)


def test_behind_edge_compose_drops_host_ports_and_joins_edge_network():
    compose_path = REPO_ROOT / "deploy" / "docker-compose.behind-edge.yml"
    raw = compose_path.read_text(encoding="utf-8")
    assert "ports: !reset []" in raw

    data = yaml.load(raw, Loader=_ComposeSafeLoader)
    nginx = data["services"]["nginx"]

    # Zero host port bindings
    assert nginx["ports"] == []

    # High nofile limit preserved
    assert nginx["ulimits"]["nofile"]["soft"] >= 65536
    assert nginx["ulimits"]["nofile"]["hard"] >= 65536

    # Attached to external edge-proxy-net with lms-edge-upstream alias
    edge_net = nginx["networks"]["edge-proxy-net"]
    assert "lms-edge-upstream" in edge_net["aliases"]
    assert data["networks"]["edge-proxy-net"]["external"] is True

    # Uses internal behind-edge nginx config
    assert any("default.behind-edge.conf:/etc/nginx/conf.d/default.conf:ro" in v for v in nginx["volumes"])


def test_behind_edge_nginx_config_is_internal_http_with_required_routes():
    conf = (REPO_ROOT / "deploy" / "nginx" / "default.behind-edge.conf").read_text(encoding="utf-8")

    # Internal HTTP only — TLS terminates at edge-nginx
    assert "listen 80 default_server;" in conf
    assert "listen 443" not in conf
    assert "ssl_certificate" not in conf

    # Required proxy, upload, static, private media, and streaming directives
    assert "resolver 127.0.0.11 valid=10s ipv6=off;" in conf
    assert "client_max_body_size 50m;" in conf
    assert "location /static/" in conf
    assert "location /internal/media/" in conf
    assert "location /_private_media/" in conf
    assert "internal;" in conf
    assert "location /api/" in conf
    assert "location /admin/" in conf
    assert "location /ws/" in conf
    assert "location ^~ /healthz/" in conf
    assert "proxy_buffering off;" in conf
    assert "try_files $uri $uri/ /index.html;" in conf


def test_remote_deploy_respects_compose_file_and_behind_edge_override():
    script = (REPO_ROOT / "deploy" / "remote-deploy.sh").read_text(encoding="utf-8")

    assert "COMPOSE_FILE=" in script
    assert "docker-compose.behind-edge.yml" in script
    assert "BEHIND_EDGE=" in script
    assert 'docker compose "${COMPOSE_ARGS[@]}"' in script
    # Must not hardcode standalone compose file on pull/up/exec calls
    assert "docker compose --env-file .env.prod -f docker-compose.prod.yml pull" not in script
    assert "docker compose --env-file .env.prod -f docker-compose.prod.yml up -d" not in script
    # Preserve bounded Telegram webhook call invariant
    assert "ensure_telegram_webhook" in script
