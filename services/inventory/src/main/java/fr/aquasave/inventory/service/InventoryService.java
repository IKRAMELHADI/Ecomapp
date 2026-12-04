package fr.aquasave.inventory.service;

import fr.aquasave.inventory.dto.StockResponse;
import fr.aquasave.inventory.dto.WarehouseResponse;
import fr.aquasave.inventory.repository.InventoryRepository;
import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class InventoryService {
    private final InventoryRepository repository;

    public InventoryService(InventoryRepository repository) {
        this.repository = repository;
    }

    public List<WarehouseResponse> warehouses() {
        return repository.warehouses().stream()
                .map(warehouse -> new WarehouseResponse(warehouse.id(), warehouse.name(), warehouse.capacityUnits()))
                .toList();
    }

    public List<StockResponse> stock(int productId) {
        return repository.stock(productId).stream()
                .map(stock -> new StockResponse(stock.productId(), stock.warehouseId(), stock.quantity(),
                        stock.reservedQuantity(), stock.quantity() - stock.reservedQuantity()))
                .toList();
    }
}
