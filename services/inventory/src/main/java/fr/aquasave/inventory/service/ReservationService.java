package fr.aquasave.inventory.service;

import fr.aquasave.inventory.dto.CreateReservationRequest;
import fr.aquasave.inventory.dto.ReservationResponse;
import fr.aquasave.inventory.repository.ReservationRepository;
import fr.aquasave.inventory.repository.InventoryRepository;
import fr.aquasave.inventory.entity.Reservation;
import java.util.UUID;
import java.util.Map;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class ReservationService {
    private final ReservationRepository repository;
    private final InventoryRepository inventoryRepository;

    public ReservationService(ReservationRepository repository, InventoryRepository inventoryRepository) {
        this.repository = repository;
        this.inventoryRepository = inventoryRepository;
    }

    public static class NotFound extends RuntimeException {}
    public static class Conflict extends RuntimeException {
        public Conflict(String message) { super(message); }
    }

    public record Creation(ReservationResponse reservation, boolean created) {}

    @Transactional
    public Creation reserve(CreateReservationRequest request, String key, UUID correlationId) {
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
        emitStock(inserted.get(), "stock_reserved", correlationId);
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
    public ReservationResponse confirm(UUID id, UUID correlationId) {
        return finish(id, "confirmed", correlationId);
    }

    @Transactional
    public ReservationResponse release(UUID id, UUID correlationId) {
        return finish(id, "released", correlationId);
    }

    private ReservationResponse finish(UUID id, String target, UUID correlationId) {
        var reservation = repository.lock(id).orElseThrow(NotFound::new);
        if (reservation.status().equals(target)) {
            return response(reservation);
        }
        if (!reservation.status().equals("reserved")) {
            throw new Conflict("Cette réservation est déjà dans un autre état final.");
        }
        var warehouse = target.equals("confirmed")
                ? inventoryRepository.lockWarehouse(reservation.warehouseId()).orElseThrow(NotFound::new) : null;
        if (!repository.finishStock(reservation, target.equals("confirmed"))) {
            throw new Conflict("Le stock réservé est incohérent ; aucune modification effectuée.");
        }
        var updated = repository.setStatus(id, target);
        UUID correlation = correlationId != null ? correlationId : id;
        emitStock(updated, "stock_" + target, correlation);
        if (warehouse != null) {
            inventoryRepository.emitWarehouse(warehouse, correlation);
        }
        return response(updated);
    }

    private void emitStock(Reservation reservation, String type, UUID correlationId) {
        // The preceding UPDATE holds this row until transaction completion.
        var stock = inventoryRepository.lockStock(reservation.productId(), reservation.warehouseId()).orElseThrow();
        inventoryRepository.writeOutbox(type, stock.productId() + "-" + stock.warehouseId(),
                correlationId != null ? correlationId : reservation.id(), Map.of(
                        "reservation_id", reservation.id().toString(), "order_id", reservation.orderId(),
                        "product_id", stock.productId(), "warehouse_id", stock.warehouseId(),
                        "quantity", reservation.quantity(),
                        "available_quantity", stock.quantity() - stock.reservedQuantity()));
    }

    private ReservationResponse response(Reservation reservation) {
        return new ReservationResponse(reservation.id(), reservation.orderId(), reservation.productId(),
                reservation.warehouseId(), reservation.quantity(), reservation.status());
    }
}
