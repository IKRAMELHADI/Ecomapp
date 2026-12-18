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

    private static final Set<String> KNOWN_ROLES = Set.of("admin", "catalog_manager", "analyst", "logistics",
            "service_account", "customer");
    private static final Set<String> TECHNICAL_SUBJECTS = Set.of("orders", "dashboard");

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
                    || !"aquasave-auth".equals(claims.getIssuer())
                    || !claims.getAudience().contains("aquasave-api")
                    || claims.getSubject()==null || claims.getSubject().isBlank()
                    || claims.getNotBeforeTime()!=null && claims.getNotBeforeTime().toInstant().isAfter(Instant.now()))
                return 401;
            Set<String> roles = roles(raw);
            if (raw.containsKey("role") || roles.isEmpty()) return 401;
            boolean technical = roles.contains("service_account");
            request.setAttribute("sub", claims.getSubject());
            if (technical != TECHNICAL_SUBJECTS.contains(claims.getSubject())
                    || technical && ((List<?>)raw.get("roles")).size() != 1
                    || roles.contains("customer")) return 403;
            return permitted(roles, claims.getSubject(), request.getMethod(), request.getRequestURI()) ? 0 : 403;
        } catch (Exception invalid) {
            return 401;
        }
    }

    private static Set<String> roles(java.util.Map<String, Object> raw) {
        Set<String> roles = new HashSet<>();
        if (raw.get("roles") instanceof List<?> list) {
            for (Object entry : list) {
                if (!(entry instanceof String value) || !KNOWN_ROLES.contains(value)) return Set.of();
                roles.add(value);
            }
        }
        return roles;
    }

    private static boolean permitted(Set<String> roles, String subject, String method, String path) {
        if (roles.contains("admin")) {
            return true;
        }
        boolean inventoryRead = "GET".equals(method) && "/v1/inventory".equals(path);
        boolean reservation = "POST".equals(method) && ("/v1/reservations".equals(path)
                || path.matches("/v1/reservations/[^/]+/(confirm|release)"));
        if (roles.contains("service_account")) {
            if ("dashboard".equals(subject)) return inventoryRead;
            // Orders lit la disponibilité ici au lieu du schéma inventory.
            if ("orders".equals(subject) && inventoryRead) return true;
            return reservation || ("POST".equals(method) && path.matches("/v1/reservations/[^/]+/restore"));
        }
        boolean reader = roles.contains("analyst") || roles.contains("logistics");
        if ("POST".equals(method) && ("/v1/inventory/allocation/recommend".equals(path)
                || "/v1/inventory/allocation/compare".equals(path))) return reader;
        // catalog_manager lit le stock pour la colonne stock de l'onglet Catalogue, pas les entrepôts.
        if (inventoryRead) return reader || roles.contains("catalog_manager");
        if ("GET".equals(method) && "/v1/warehouses".equals(path)) return reader;
        if ("POST".equals(method) && ("/v1/warehouses".equals(path) || "/v1/inventory".equals(path))) {
            return roles.contains("logistics");
        }
        if ("PUT".equals(method) && path.matches("/v1/inventory/[^/]+")) return roles.contains("logistics");
        return reservation && roles.contains("logistics");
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
                org.slf4j.LoggerFactory.getLogger(ServiceFilter.class).warn("access_denied sub={} method={} path={} status={}",
                        req.getAttribute("sub") == null ? "-" : req.getAttribute("sub"), req.getMethod(), req.getRequestURI(), error);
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
