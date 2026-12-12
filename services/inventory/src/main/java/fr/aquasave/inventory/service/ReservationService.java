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
        // Write stock_reserved event
        inventoryRepository.writeOutbox("stock_reserved",
                inserted.get().productId() + "-" + inserted.get().warehouseId(),
                correlationId != null ? correlationId : inserted.get().id(),
                java.util.Map.of(
                        "reservation_id", inserted.get().id().toString(),
                        "order_id", inserted.get().orderId(),
                        "product_id", inserted.get().productId(),
                        "warehouse_id", inserted.get().warehouseId(),
                        "quantity", inserted.get().quantity(),
                        "available_quantity", inserted.get().quantity() - inserted.get().reservedQuantity()
                ));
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
        if (!repository.finishStock(reservation, target.equals("confirmed"))) {
            throw new Conflict("Le stock réservé est incohérent ; aucune modification effectuée.");
        }
        var updated = repository.setStatus(id, target);
        // Write outbox event for stock released or confirmed
        if (target.equals("released")) {
            inventoryRepository.writeOutbox("stock_released",
                    reservation.productId() + "-" + reservation.warehouseId(),
                    correlationId != null ? correlationId : reservation.id(),
                    java.util.Map.of(
                            "reservation_id", reservation.id().toString(),
                            "order_id", reservation.orderId(),
                            "product_id", reservation.productId(),
                            "warehouse_id", reservation.warehouseId(),
                            "quantity", reservation.quantity(),
                            "available_quantity", reservation.quantity() - (target.equals("confirmed") ? reservation.quantity() : 0)
                    ));
        } else if (target.equals("confirmed")) {
            inventoryRepository.writeOutbox("stock_released",
                    reservation.productId() + "-" + reservation.warehouseId(),
                    correlationId != null ? correlationId : reservation.id(),
                    java.util.Map.of(
                            "reservation_id", reservation.id().toString(),
                            "order_id", reservation.orderId(),
                            "product_id", reservation.productId(),
                            "warehouse_id", reservation.warehouseId(),
                            "quantity", reservation.quantity(),
                            "available_quantity", 0
                    ));
            // Also publish warehouse_stock_updated for logistics
            inventoryRepository.writeOutbox("warehouse_stock_updated",
                    reservation.productId() + "-" + reservation.warehouseId(),
                    reservation.id(),
                    java.util.Map.of(
                            "product_id", reservation.productId(),
                            "warehouse_id", reservation.warehouseId(),
                            "available_quantity", 0,
                            "reserved_quantity", 0
                    ));
        }
        return response(repository.setStatus(id, target));
    }

    private ReservationResponse response(Reservation reservation) {
        return new ReservationResponse(reservation.id(), reservation.orderId(), reservation.productId(),
                reservation.warehouseId(), reservation.quantity(), reservation.status());
    }
}
