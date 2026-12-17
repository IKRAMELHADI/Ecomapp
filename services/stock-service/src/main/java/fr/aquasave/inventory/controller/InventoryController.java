package fr.aquasave.inventory.controller;

import fr.aquasave.inventory.allocation.AllocationStrategyType;
import fr.aquasave.inventory.dto.AllocationRecommendationRequest;
import fr.aquasave.inventory.dto.AllocationRecommendationResponse;
import fr.aquasave.inventory.dto.StockResponse;
import fr.aquasave.inventory.dto.CreateStockRequest;
import fr.aquasave.inventory.dto.CreateWarehouseRequest;
import fr.aquasave.inventory.dto.UpdateStockRequest;
import jakarta.validation.Valid;
import fr.aquasave.inventory.dto.WarehouseResponse;
import fr.aquasave.inventory.service.AllocationService;
import fr.aquasave.inventory.service.InventoryService;
import java.util.List;
import java.util.Locale;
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
    private final AllocationService allocationService;

    public InventoryController(InventoryService service, AllocationService allocationService) {
        this.service = service;
        this.allocationService = allocationService;
    }

    @PostMapping("/v1/warehouses")
    @ResponseStatus(HttpStatus.CREATED)
    public WarehouseResponse createWarehouse(@Valid @RequestBody CreateWarehouseRequest request) {
        return service.createWarehouse(request);
    }

    @PostMapping("/v1/inventory/allocation/compare")
    public AllocationService.Comparison compareAllocation(@Valid @RequestBody AllocationRecommendationRequest request) {
        if (request.strategy() != null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return allocationService.compare(request.productId(), request.quantity());
    }

    @PostMapping("/v1/inventory/allocation/recommend")
    public AllocationRecommendationResponse recommendAllocation(
            @Valid @RequestBody AllocationRecommendationRequest request) {
        AllocationStrategyType strategy = null;
        if (request.strategy() != null) {
            if (request.strategy().isBlank()) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
            }
            try {
                strategy = AllocationStrategyType.valueOf(request.strategy().trim().toUpperCase(Locale.ROOT));
            } catch (IllegalArgumentException invalid) {
                throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
            }
        }
        return allocationService.recommend(request.productId(), request.quantity(), strategy);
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
    public List<StockResponse> stock(@RequestParam(value = "product_id", required = false) String productIdStr,
            @RequestParam(required = false) String cursor,
            @RequestParam(required = false) String limit) {
        if (productIdStr != null) {
            if (cursor != null || limit != null || productIdStr.trim().isEmpty()) {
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
        // Data API consumes the complete array when pagination is omitted.
        try {
            Integer size = limit == null ? null : Integer.valueOf(limit);
            if (size != null && (size < 1 || size > 100)) throw new NumberFormatException();
            if (cursor == null) return service.allStock(0, 0, size);
            if (!cursor.matches("[1-9][0-9]{0,9}-[1-9][0-9]{0,9}")) throw new NumberFormatException();
            String[] ids = cursor.split("-");
            return service.allStock(Integer.parseInt(ids[0]), Integer.parseInt(ids[1]), size);
        } catch (NumberFormatException invalid) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
    }
}
