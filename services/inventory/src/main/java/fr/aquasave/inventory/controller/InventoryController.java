package fr.aquasave.inventory.controller;

import fr.aquasave.inventory.dto.StockResponse;
import fr.aquasave.inventory.dto.WarehouseResponse;
import fr.aquasave.inventory.service.InventoryService;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
public class InventoryController {
    private final InventoryService service;

    public InventoryController(InventoryService service) {
        this.service = service;
    }

    @GetMapping("/v1/warehouses")
    public List<WarehouseResponse> warehouses() {
        return service.warehouses();
    }

    @GetMapping("/v1/inventory")
    public List<StockResponse> stock(@RequestParam("product_id") int productId) {
        if (productId <= 0) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return service.stock(productId);
    }
}
