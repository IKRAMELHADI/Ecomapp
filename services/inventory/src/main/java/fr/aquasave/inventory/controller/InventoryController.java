package fr.aquasave.inventory.controller;

import fr.aquasave.inventory.dto.StockResponse;
import fr.aquasave.inventory.dto.CreateStockRequest;
import fr.aquasave.inventory.dto.CreateWarehouseRequest;
import fr.aquasave.inventory.dto.UpdateStockRequest;
import jakarta.validation.Valid;
import fr.aquasave.inventory.dto.WarehouseResponse;
import fr.aquasave.inventory.service.InventoryService;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
public class InventoryController {
    private final InventoryService service;

    public InventoryController(InventoryService service) {
        this.service = service;
    }

    @PostMapping("/v1/warehouses")
    @ResponseStatus(HttpStatus.CREATED)
    public WarehouseResponse createWarehouse(@Valid @RequestBody CreateWarehouseRequest request) {
        return service.createWarehouse(request);
    }

    @PostMapping("/v1/inventory")
    @ResponseStatus(HttpStatus.CREATED)
    public StockResponse createStock(@Valid @RequestBody CreateStockRequest request) {
        return service.createStock(request);
    }

    @PutMapping("/v1/inventory/{product_id}")
    public StockResponse updateStock(@PathVariable("product_id") int productId, @Valid @RequestBody UpdateStockRequest request) {
        if (productId <= 0) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return service.updateStock(productId, request);
    }

    @GetMapping("/v1/warehouses")
    public List<WarehouseResponse> warehouses() {
        return service.warehouses();
    }

    @GetMapping("/v1/inventory")
    public List<StockResponse> stock(@RequestParam(value = "product_id", required = false) String productIdStr) {
        if (productIdStr != null) {
            if (productIdStr.trim().isEmpty()) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
            }
            try {
                int productId = Integer.parseInt(productIdStr);
                if (productId <= 0) {
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
                }
                return service.stock(productId);
            } catch (NumberFormatException e) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
            }
        }
        return service.allStock();
    }
}
