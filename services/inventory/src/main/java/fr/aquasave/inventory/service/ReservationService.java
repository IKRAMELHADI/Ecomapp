package fr.aquasave.inventory.service;

import fr.aquasave.inventory.dto.CreateReservationRequest;
import fr.aquasave.inventory.dto.ReservationResponse;
import fr.aquasave.inventory.repository.ReservationRepository;
import fr.aquasave.inventory.repository.ReservationRepository.Reservation;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ReservationService {
    private final ReservationRepository repository;

    public ReservationService(ReservationRepository repository) {
        this.repository = repository;
    }

    public static class NotFound extends RuntimeException {}
    public static class Conflict extends RuntimeException {
        public Conflict(String message) { super(message); }
    }

    public record Creation(ReservationResponse reservation, boolean created) {}

    @Transactional
    public Creation reserve(CreateReservationRequest request, String key) {
        var existing = repository.byKey(key);
        if (existing.isPresent()) {
            return replay(existing.get(), request);
        }
        var inserted = repository.insert(UUID.randomUUID(), request.orderId(), request.productId(),
                request.warehouseId(), request.quantity(), key);
        if (inserted.isEmpty()) {
            // A concurrent request may have committed between the first lookup and INSERT.
            var winner = repository.byKey(key);
            if (winner.isPresent()) {
                return replay(winner.get(), request);
            }
            throw new NotFound();
        }
        if (!repository.reserveStock(inserted.get())) {
            // RuntimeException rolls back both the new reservation and its key.
            throw new Conflict("Stock disponible insuffisant.");
        }
        return new Creation(response(inserted.get()), true);
    }

    private Creation replay(Reservation existing, CreateReservationRequest request) {
        if (existing.orderId() != request.orderId() || existing.productId() != request.productId()
                || existing.warehouseId() != request.warehouseId() || existing.quantity() != request.quantity()) {
            throw new Conflict("Cette clé d'idempotence correspond à une autre demande.");
        }
        return new Creation(response(existing), false);
    }

    @Transactional
    public ReservationResponse confirm(UUID id) {
        return finish(id, "confirmed");
    }

    @Transactional
    public ReservationResponse release(UUID id) {
        return finish(id, "released");
    }

    private ReservationResponse finish(UUID id, String target) {
        var reservation = repository.lock(id).orElseThrow(NotFound::new);
        if (reservation.status().equals(target)) {
            return response(reservation);
        }
        if (!reservation.status().equals("reserved")) {
            throw new Conflict("Cette réservation est déjà dans un autre état final.");
        }
        if (!repository.finishStock(reservation, target.equals("confirmed"))) {
            throw new Conflict("Le stock réservé est incohérent ; aucune modification effectuée.");
        }
        return response(repository.setStatus(id, target));
    }

    private ReservationResponse response(Reservation reservation) {
        return new ReservationResponse(reservation.id(), reservation.orderId(), reservation.productId(),
                reservation.warehouseId(), reservation.quantity(), reservation.status());
    }
}
