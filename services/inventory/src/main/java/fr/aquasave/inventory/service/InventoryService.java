package fr.aquasave.inventory.service;

import fr.aquasave.inventory.dto.StockResponse;
import fr.aquasave.inventory.dto.CreateStockRequest;
import fr.aquasave.inventory.dto.CreateWarehouseRequest;
import fr.aquasave.inventory.dto.WarehouseResponse;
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

    @Transactional
    public WarehouseResponse createWarehouse(CreateWarehouseRequest request) {
        var warehouse = repository.createWarehouse(request.name().strip(), request.capacityUnits());
        return new WarehouseResponse(warehouse.id(), warehouse.name(), warehouse.capacityUnits());
    }

    public static class WarehouseNotFound extends RuntimeException {}
    public static class CapacityExceeded extends RuntimeException {}

    @Transactional
    public StockResponse createStock(CreateStockRequest request) {
        // Serialize initializations in the same warehouse, including different products.
        var warehouse = repository.lockWarehouse(request.warehouseId()).orElseThrow(WarehouseNotFound::new);
        if (repository.warehouseQuantity(warehouse.id()) + request.quantity() > warehouse.capacityUnits()) {
            throw new CapacityExceeded();
        }
        var stock = repository.createStock(request.productId(), request.warehouseId(), request.quantity());
        return new StockResponse(stock.productId(), stock.warehouseId(), stock.quantity(),
                stock.reservedQuantity(), stock.quantity());
    }
}
