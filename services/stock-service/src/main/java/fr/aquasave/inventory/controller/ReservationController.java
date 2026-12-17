package fr.aquasave.inventory.controller;

import fr.aquasave.inventory.dto.CreateReservationRequest;
import fr.aquasave.inventory.dto.ReservationResponse;
import fr.aquasave.inventory.service.ReservationService;
import jakarta.validation.Valid;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
public class ReservationController {
    private final ReservationService service;

    public ReservationController(ReservationService service) {
        this.service = service;
    }

    @PostMapping("/v1/reservations")
    public ResponseEntity<ReservationResponse> reserve(@Valid @RequestBody CreateReservationRequest request,
            @RequestHeader("Idempotency-Key") String key,
            @RequestHeader(value = "X-Correlation-ID", required = false) UUID correlationId) {
        // Printable ASCII, no spaces, 1..200 characters. Keys are opaque and case-sensitive.
        if (!key.matches("[!-~]{1,200}")) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        var creation = service.reserve(request, key, correlationId);
        return ResponseEntity.status(creation.created() ? HttpStatus.CREATED : HttpStatus.OK)
                .body(creation.reservation());
    }

    @PostMapping("/v1/reservations/{id}/confirm")
    public ReservationResponse confirm(@PathVariable UUID id,
            @RequestHeader(value = "X-Correlation-ID", required = false) UUID correlationId) {
        return service.confirm(id, correlationId);
    }

    @PostMapping("/v1/reservations/{id}/restore")
    public ReservationResponse restore(@PathVariable UUID id, @RequestHeader("X-Correlation-ID") UUID correlationId,
            @RequestHeader("Idempotency-Key") String key) {
        if (!key.matches("[!-~]{1,200}")) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return service.restore(id, correlationId);
    }

    @PostMapping("/v1/reservations/{id}/release")
    public ReservationResponse release(@PathVariable UUID id,
            @RequestHeader(value = "X-Correlation-ID", required = false) UUID correlationId) {
        return service.release(id, correlationId);
    }
}
