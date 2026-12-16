package fr.aquasave.inventory;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.crypto.MACVerifier;
import com.nimbusds.jwt.SignedJWT;
import io.prometheus.client.CollectorRegistry;
import io.prometheus.client.Counter;
import io.prometheus.client.Gauge;
import io.prometheus.client.Histogram;
import io.prometheus.client.exporter.common.TextFormat;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

@Component
public class ServiceFilter extends OncePerRequestFilter {
    private final JdbcTemplate db;
    private final byte[] key;
    private final CollectorRegistry registry = new CollectorRegistry();
    private final Counter requests = Counter.build("aquasave_http_requests_total", "Completed requests")
            .labelNames("status_class").register(registry);
    private final Histogram latency = Histogram.build("aquasave_http_request_duration_seconds", "HTTP duration")
            .buckets(.005,.01,.025,.05,.1,.25,.5,1,2.5,5,10).register(registry);
    private final Gauge ready = Gauge.build("aquasave_service_ready", "Dependencies accessible").register(registry);
    private final Gauge outbox = Gauge.build("aquasave_outbox_events", "Outbox snapshot")
            .labelNames("state").register(registry);
    private static final List<String> STATES = List.of("pending","published","errors","retries","rejected");

    public ServiceFilter(JdbcTemplate db, @Value("${AQUASAVE_JWT_SECRET:}") String secret) {
        this.db = db;
        this.key = secret.getBytes(StandardCharsets.UTF_8);
        for (int i=1; i<=5; i++) requests.labels(i+"xx");
    }

    private boolean check(boolean metrics) {
        try {
            if (metrics) {
                var row = db.queryForMap("""
                        SELECT count(*) FILTER (WHERE NOT published AND rejected_at IS NULL) pending,
                               count(*) FILTER (WHERE published) published,
                               count(*) FILTER (WHERE last_error IS NOT NULL AND NOT published) errors,
                               coalesce(sum(attempts),0) retries,
                               count(*) FILTER (WHERE rejected_at IS NOT NULL) rejected
                        FROM inventory.outbox
                        """);
                STATES.forEach(s -> outbox.labels(s).set(((Number)row.get(s)).doubleValue()));
            } else {
                db.queryForObject("SELECT 1", Integer.class);
            }
            return key.length >= 32;
        } catch (RuntimeException unavailable) {
            if (metrics) STATES.forEach(s -> outbox.labels(s).set(Double.NaN));
            return false;
        }
    }

    private static final Set<String> KNOWN_ROLES = Set.of("admin", "logistics_operator", "orders_service",
            "order_operator", "analyst", "viewer", "payment_operator", "catalog_manager", "customer",
            "data_service");
    private static final Set<String> READ_ROLES = Set.of("logistics_operator", "orders_service", "order_operator",
            "analyst");
    private static final Set<String> RESERVATION_ROLES = Set.of("logistics_operator", "orders_service");

    private int authorize(HttpServletRequest request) {
        if (key.length < 32) return 503;
        var headers = Collections.list(request.getHeaders("Authorization"));
        if (headers.size()!=1) return 401;
        String header=headers.getFirst();
        if (!header.regionMatches(true,0,"Bearer ",0,7) || header.length()>4103) return 401;
        try {
            var jwt = SignedJWT.parse(header.substring(7));
            if (!JWSAlgorithm.HS256.equals(jwt.getHeader().getAlgorithm()) ||
                    !jwt.verify(new MACVerifier(key))) return 401;
            var raw = jwt.getPayload().toJSONObject();
            var claims = jwt.getJWTClaimsSet();
            long now = Instant.now().getEpochSecond();
            if (!(raw.get("iat") instanceof Long issued) || !(raw.get("exp") instanceof Long expires)
                    || issued < 0 || issued > now || expires <= now || expires-issued > 900
                    || !"aquasave-gateway".equals(claims.getIssuer())
                    || !claims.getAudience().contains("aquasave-api")
                    || claims.getSubject()==null || claims.getSubject().isEmpty()
                    || claims.getNotBeforeTime()!=null && claims.getNotBeforeTime().toInstant().isAfter(Instant.now()))
                return 401;
            Set<String> roles = roles(raw, claims);
            if (roles.stream().noneMatch(KNOWN_ROLES::contains)) return 401;
            return permitted(roles, request.getMethod(), request.getRequestURI()) ? 0 : 403;
        } catch (Exception invalid) {
            return 401;
        }
    }

    private static Set<String> roles(java.util.Map<String, Object> raw,
            com.nimbusds.jwt.JWTClaimsSet claims) throws java.text.ParseException {
        Set<String> roles = new HashSet<>();
        String role = claims.getStringClaim("role");
        if (role != null && !role.isBlank()) roles.add(role);
        if (raw.get("roles") instanceof List<?> list) {
            for (Object entry : list) {
                if (entry instanceof String value && !value.isBlank()) roles.add(value);
            }
        }
        return roles;
    }

    private static boolean permitted(Set<String> roles, String method, String path) {
        if (roles.contains("admin")) {
            return true;
        }
        if ("GET".equals(method)) {
            if ("/v1/inventory".equals(path) && roles.contains("data_service")) {
                return true;
            }
            return roles.stream().anyMatch(READ_ROLES::contains);
        }
        if ("POST".equals(method) && (path.equals("/v1/reservations")
                || path.matches("/v1/reservations/[^/]+/(confirm|release)"))) {
            return roles.stream().anyMatch(RESERVATION_ROLES::contains);
        }
        if (roles.contains("logistics_operator")) {
            if ("POST".equals(method) && (path.equals("/v1/warehouses") || path.equals("/v1/inventory"))) {
                return true;
            }
            if ("PUT".equals(method) && path.matches("/v1/inventory/[^/]+")) {
                return true;
            }
        }
        return false;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain)
            throws IOException, ServletException {
        String path = req.getRequestURI();
        if (Set.of("/health","/ready","/metrics").contains(path)) {
            if (!"GET".equals(req.getMethod())) {
                res.setHeader("Allow","GET");
                res.setStatus(405);
                return;
            }
            res.setContentType("application/json");
            if (path.equals("/health")) {
                res.getWriter().write("{\"status\":\"ok\"}");
                return;
            }
            boolean ok = check(path.equals("/metrics"));
            ready.set(ok ? 1 : 0);
            if (path.equals("/metrics")) {
                res.setContentType(TextFormat.CONTENT_TYPE_004);
                TextFormat.write004(res.getWriter(), registry.metricFamilySamples());
            } else {
                res.setStatus(ok ? 200 : 503);
                res.getWriter().write("{\"ready\":"+ok+"}");
            }
            return;
        }
        var timer = latency.startTimer();
        int status = 500;
        try {
            int error = authorize(req);
            if (error == 0) chain.doFilter(req,res);
            else {
                if (error==401) res.setHeader("WWW-Authenticate","Bearer");
                res.setStatus(error);
                res.setContentType("application/json");
                res.getWriter().write("{\"status\":"+error+"}");
            }
            status = res.getStatus();
        } finally {
            timer.observeDuration();
            requests.labels(status/100+"xx").inc();
        }
    }
}
