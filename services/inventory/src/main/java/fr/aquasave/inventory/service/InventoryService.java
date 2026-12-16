package fr.aquasave.inventory.service;

import fr.aquasave.inventory.dto.StockResponse;
import fr.aquasave.inventory.dto.CreateStockRequest;
import fr.aquasave.inventory.dto.CreateWarehouseRequest;
import fr.aquasave.inventory.dto.WarehouseResponse;
import fr.aquasave.inventory.dto.UpdateStockRequest;
import fr.aquasave.inventory.repository.InventoryRepository;
import java.util.List;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class InventoryService {
    private final InventoryRepository repository;

    public InventoryService(InventoryRepository repository) {
        this.repository = repository;
    }

    @Transactional(readOnly = true)
    public List<WarehouseResponse> warehouses() {
        return repository.warehouses().stream()
                .map(warehouse -> new WarehouseResponse(warehouse.id(), warehouse.name(), warehouse.capacityUnits()))
                .toList();
    }

    @Transactional(readOnly = true)
    public List<StockResponse> stock(int productId) {
        return repository.stock(productId).stream()
                .map(stock -> new StockResponse(stock.productId(), stock.warehouseId(), stock.quantity(),
                        stock.reservedQuantity(), stock.quantity() - stock.reservedQuantity()))
                .toList();
    }

    @Transactional(readOnly = true)
    public List<StockResponse> allStock(int product, int warehouse, Integer limit) {
        return repository.allStock(product, warehouse, limit).stream()
                .map(stock -> new StockResponse(stock.productId(), stock.warehouseId(), stock.quantity(),
                        stock.reservedQuantity(), stock.quantity() - stock.reservedQuantity()))
                .toList();
    }

    @Transactional
    public WarehouseResponse createWarehouse(CreateWarehouseRequest request) {
        var warehouse = repository.createWarehouse(request.name().strip(), request.capacityUnits());
        return new WarehouseResponse(warehouse.id(), warehouse.name(), warehouse.capacityUnits());
    }

    public static class WarehouseNotFound extends RuntimeException {}
    public static class CapacityExceeded extends RuntimeException {}
    public static class StockNotFound extends RuntimeException {}
    public static class StockConflict extends RuntimeException {
        public StockConflict(String message) { super(message); }
    }

    @Transactional
    public StockResponse updateStock(int productId, UpdateStockRequest request) {
        // Same lock order as creation; serialize all capacity-increasing writes per warehouse.
        var warehouse = repository.lockWarehouse(request.warehouseId()).orElseThrow(WarehouseNotFound::new);
        var current = repository.lockStock(productId, warehouse.id()).orElseThrow(StockNotFound::new);
        if (current.quantity() != request.expectedQuantity()) {
            throw new StockConflict("Le stock a changé ; relire sa quantité avant de réessayer.");
        }
        if (request.quantity() < current.reservedQuantity()) {
            throw new StockConflict("La quantité totale ne peut pas être inférieure à la quantité réservée.");
        }
        long total = repository.warehouseQuantity(warehouse.id()) - current.quantity() + request.quantity();
        if (total > warehouse.capacityUnits()) {
            throw new CapacityExceeded();
        }
        var updated = repository.setQuantity(productId, warehouse.id(), request.quantity());
        if (updated.quantity() != current.quantity()) {
            var correlation = java.util.UUID.randomUUID();
            repository.writeOutbox("stock_adjusted", productId + "-" + warehouse.id(), correlation,
                    java.util.Map.of("product_id", productId, "warehouse_id", warehouse.id(),
                            "quantity", updated.quantity(),
                            "available_quantity", updated.quantity() - updated.reservedQuantity()));
            repository.emitWarehouse(warehouse, correlation);
        }
        return new StockResponse(updated.productId(), updated.warehouseId(), updated.quantity(),
                updated.reservedQuantity(), updated.quantity() - updated.reservedQuantity());
    }

    @Transactional
    public StockResponse createStock(CreateStockRequest request) {
        // Serialize initializations in the same warehouse, including different products.
        var warehouse = repository.lockWarehouse(request.warehouseId()).orElseThrow(WarehouseNotFound::new);
        if (repository.warehouseQuantity(warehouse.id()) + request.quantity() > warehouse.capacityUnits()) {
            throw new CapacityExceeded();
        }
        var stock = repository.createStock(request.productId(), request.warehouseId(), request.quantity());
        repository.emitWarehouse(warehouse, java.util.UUID.randomUUID());
        return new StockResponse(stock.productId(), stock.warehouseId(), stock.quantity(),
                stock.reservedQuantity(), stock.quantity());
    }
}
