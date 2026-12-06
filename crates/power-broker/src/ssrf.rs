//! Outbound SSRF protection, DNS resolution pinning, and redirect validation.

use std::collections::BTreeSet;
use std::net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr};

use url::Url;

use crate::BrokerError;

const MAX_URL_LEN: usize = 4096;

/// Resolved remote HTTP(S) target pinned to verified global IP socket addresses.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ValidatedRemoteUrl {
    pub url: Url,
    pub scheme: String,
    pub host: String,
    pub port: u16,
    pub origin: String,
    pub pinned_addrs: Vec<SocketAddr>,
}

/// Return `true` if `ip` belongs to loopback, private, link-local, metadata, ULA, CGNAT,
/// multicast, broadcast, unspecified, or IPv4-mapped IPv6 wrapping any non-global address.
#[must_use]
pub fn is_unsafe_ip(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(v4) => is_unsafe_ipv4(v4),
        IpAddr::V6(v6) => {
            if let Some(mapped) = v6.to_ipv4_mapped() {
                return is_unsafe_ipv4(mapped);
            }
            is_unsafe_ipv6(v6)
        }
    }
}

const fn is_unsafe_ipv4(ip: Ipv4Addr) -> bool {
    let o = ip.octets();
    ip.is_loopback()
        || ip.is_private()
        || ip.is_link_local()
        || ip.is_broadcast()
        || ip.is_multicast()
        || ip.is_unspecified()
        || ip.is_documentation()
        // 0.0.0.0/8 ("this network")
        || o[0] == 0
        // 100.64.0.0/10 (CGNAT RFC 6598)
        || (o[0] == 100 && (o[1] & 0b1100_0000) == 64)
        // 198.18.0.0/15 (benchmarking RFC 2544)
        || (o[0] == 198 && (o[1] & 0b1111_1110) == 18)
        // 192.0.0.0/24 (IETF protocol assignments)
        || (o[0] == 192 && o[1] == 0 && o[2] == 0)
        // 240.0.0.0/4 (reserved / future use)
        || o[0] >= 240
}

const fn is_unsafe_ipv6(ip: Ipv6Addr) -> bool {
    let s = ip.segments();
    ip.is_loopback()
        || ip.is_unspecified()
        || ip.is_multicast()
        // Unique Local Addresses fc00::/7
        || (s[0] & 0xfe00) == 0xfc00
        // Link-local unicast fe80::/10
        || (s[0] & 0xffc0) == 0xfe80
        // Documentation 2001:db8::/32
        || (s[0] == 0x2001 && s[1] == 0x0db8)
        // Teredo 2001::/32 & ORCHIDv2 2001:20::/28
        || (s[0] == 0x2001 && s[1] == 0x0000)
        // 6to4 2002::/16 (embeds IPv4)
        || s[0] == 0x2002
        // Well-known NAT64 prefix 64:ff9b::/96 and local-use 64:ff9b:1::/48
        || (s[0] == 0x0064 && s[1] == 0xff9b && (s[2] == 0 || s[2] == 1))
}

/// Validate URL syntax/scheme/allowlist and verify it is not pointing to a forbidden host literal.
pub fn validate_url_syntax_and_literal(
    raw_url: &str,
    allowed_hosts: &[String],
    require_https: bool,
) -> Result<(Url, String, u16, String), BrokerError> {
    if raw_url.is_empty() || raw_url.len() > MAX_URL_LEN {
        return Err(BrokerError::SsrfDenied(
            "URL missing or exceeds 4096-byte limit".to_owned(),
        ));
    }
    if raw_url.bytes().any(|b| b < 0x20 || b == 0x7f) {
        return Err(BrokerError::SsrfDenied(
            "URL contains forbidden control characters".to_owned(),
        ));
    }
    let url =
        Url::parse(raw_url).map_err(|e| BrokerError::SsrfDenied(format!("Malformed URL: {e}")))?;
    let scheme = url.scheme().to_ascii_lowercase();
    if scheme != "https" && (require_https || scheme != "http") {
        return Err(BrokerError::SsrfDenied(format!(
            "Forbidden URL scheme '{scheme}'"
        )));
    }
    if !url.username().is_empty() || url.password().is_some() {
        return Err(BrokerError::SsrfDenied(
            "URL userinfo credentials are forbidden".to_owned(),
        ));
    }
    if url.fragment().is_some() {
        return Err(BrokerError::SsrfDenied(
            "URL fragments are forbidden".to_owned(),
        ));
    }
    let raw_host = url
        .host_str()
        .ok_or_else(|| BrokerError::SsrfDenied("URL missing hostname".to_owned()))?;
    let host = raw_host
        .trim_start_matches('[')
        .trim_end_matches(']')
        .trim_end_matches('.')
        .to_ascii_lowercase();
    if host.is_empty()
        || host == "localhost"
        || host == "localhost.localdomain"
        || host.ends_with(".localhost")
    {
        return Err(BrokerError::SsrfDenied(format!(
            "Forbidden local hostname '{host}'"
        )));
    }
    if let Ok(ip) = host.parse::<IpAddr>()
        && is_unsafe_ip(ip)
    {
        return Err(BrokerError::SsrfDenied(format!(
            "Forbidden non-public IP literal '{ip}'"
        )));
    }
    if !allowed_hosts.is_empty()
        && !allowed_hosts
            .iter()
            .any(|allowed| allowed.trim_end_matches('.').eq_ignore_ascii_case(&host))
    {
        return Err(BrokerError::SsrfDenied(format!(
            "Host '{host}' is not in capability allowed_hosts"
        )));
    }
    let port = url
        .port_or_known_default()
        .ok_or_else(|| BrokerError::SsrfDenied("URL port unknown".to_owned()))?;
    let origin = format!("{scheme}://{host}:{port}");
    Ok((url, host, port, origin))
}

/// Resolve all A/AAAA DNS records for `raw_url` and fail closed if any address is non-public.
pub async fn validate_and_pin_url(
    raw_url: &str,
    allowed_hosts: &[String],
    require_https: bool,
) -> Result<ValidatedRemoteUrl, BrokerError> {
    let (url, host, port, origin) =
        validate_url_syntax_and_literal(raw_url, allowed_hosts, require_https)?;

    let mut addrs: Vec<SocketAddr> = if let Ok(ip) = host.parse::<IpAddr>() {
        if is_unsafe_ip(ip) {
            return Err(BrokerError::SsrfDenied(format!(
                "Resolved IP '{ip}' is forbidden"
            )));
        }
        vec![SocketAddr::new(ip, port)]
    } else {
        let resolved = tokio::net::lookup_host((host.as_str(), port))
            .await
            .map_err(|e| {
                BrokerError::SsrfDenied(format!("DNS resolution failed for {host}: {e}"))
            })?;
        resolved.collect()
    };

    if addrs.is_empty() {
        return Err(BrokerError::SsrfDenied(format!(
            "DNS resolution returned no addresses for '{host}'"
        )));
    }
    for addr in &addrs {
        if is_unsafe_ip(addr.ip()) {
            return Err(BrokerError::SsrfDenied(format!(
                "DNS returned forbidden non-public IP '{}' for '{host}'",
                addr.ip()
            )));
        }
    }
    addrs.sort();
    addrs.dedup();

    Ok(ValidatedRemoteUrl {
        scheme: url.scheme().to_ascii_lowercase(),
        url,
        host,
        port,
        origin,
        pinned_addrs: addrs,
    })
}

const MAX_REDIRECT_HOPS: usize = 5;

/// Re-validate every HTTP redirect target against SSRF, downgrade, and loop rules.
pub async fn validate_redirect_target(
    initial_scheme: &str,
    current: &ValidatedRemoteUrl,
    location: &str,
    allowed_hosts: &[String],
    visited: &mut BTreeSet<String>,
) -> Result<ValidatedRemoteUrl, BrokerError> {
    if visited.len() > MAX_REDIRECT_HOPS {
        return Err(BrokerError::SsrfDenied(
            "Maximum redirect limit exceeded".to_owned(),
        ));
    }
    let next_url = current
        .url
        .join(location)
        .map_err(|e| BrokerError::SsrfDenied(format!("Malformed redirect URL: {e}")))?;
    let next_str = next_url.as_str().to_owned();
    if !visited.insert(next_str.clone()) {
        return Err(BrokerError::SsrfDenied("Redirect loop detected".to_owned()));
    }
    let require_https = initial_scheme.eq_ignore_ascii_case("https") || current.scheme == "https";
    let validated = validate_and_pin_url(&next_str, allowed_hosts, require_https).await?;
    if require_https && validated.scheme != "https" {
        return Err(BrokerError::SsrfDenied(
            "HTTPS to HTTP redirect downgrade forbidden".to_owned(),
        ));
    }
    Ok(validated)
}
