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
    private final AllocationService allocationService;

    public ReservationService(ReservationRepository repository, InventoryRepository inventoryRepository,
            AllocationService allocationService) {
        this.repository = repository;
        this.inventoryRepository = inventoryRepository;
        this.allocationService = allocationService;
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
        int warehouseId;
        String strategy = null;
        if (request.warehouseId() == null) {
            // Serialize automatic choices for one product and read the locked snapshot.
            if (repository.lockProductStock(request.productId()).isEmpty()) {
                throw new NotFound();
            }
            // A concurrent winner may have taken the last units while we waited.
            var winner = repository.byKey(key);
            if (winner.isPresent()) return replay(winner.get(), request);
            var decision = allocationService.suggest(request.productId(), request.quantity());
            if (decision.selectedWarehouseId() == null) {
                throw new Conflict("Stock disponible insuffisant.");
            }
            warehouseId = decision.selectedWarehouseId();
            strategy = decision.strategy().name();
        } else {
            warehouseId = request.warehouseId();
        }
        var inserted = repository.insert(UUID.randomUUID(), request.orderId(), request.productId(),
                warehouseId, request.quantity(), key, strategy);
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
                || (request.warehouseId() == null) != (existing.allocationStrategy() != null)
                || request.warehouseId() != null && existing.warehouseId() != request.warehouseId()
                || existing.quantity() != request.quantity()) {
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

    @Transactional
    public ReservationResponse restore(UUID id, UUID correlation) {
        var sale = repository.lock(id).orElseThrow(NotFound::new);
        if ("restored".equals(sale.status())) return response(sale);
        if (!"confirmed".equals(sale.status())) throw new Conflict("Réservation non confirmée.");
        var warehouse = inventoryRepository.lockWarehouse(sale.warehouseId()).orElseThrow(NotFound::new);
        var stock = inventoryRepository.lockStock(sale.productId(), sale.warehouseId()).orElseThrow(NotFound::new);
        if (inventoryRepository.warehouseQuantity(sale.warehouseId()) + sale.quantity() > warehouse.capacityUnits())
            throw new Conflict("Capacité insuffisante pour restaurer le stock.");
        int quantity = Math.addExact(stock.quantity(), sale.quantity());
        inventoryRepository.setQuantity(sale.productId(), sale.warehouseId(), quantity);
        var restored = repository.setStatus(id, "restored");
        inventoryRepository.writeOutbox("stock_adjusted", sale.productId() + "-" + sale.warehouseId(),
                correlation, Map.of("reservation_id", id.toString(), "order_id", sale.orderId(),
                "warehouse_id", sale.warehouseId(), "product_id", sale.productId(),
                "quantity", quantity, "delta", sale.quantity(), "reason", "order_cancellation",
                "available_quantity", quantity - stock.reservedQuantity()));
        inventoryRepository.emitWarehouse(warehouse, correlation);
        return response(restored);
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
                reservation.warehouseId(), reservation.quantity(), reservation.status(), reservation.allocationStrategy());
    }
}
