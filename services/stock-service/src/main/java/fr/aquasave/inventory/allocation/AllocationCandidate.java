package fr.aquasave.inventory.allocation;

public record AllocationCandidate(int warehouseId, String warehouseName, long capacityUnits,
                                  long warehouseStockUnits, long productQuantity, long productReservedQuantity) {
    public AllocationCandidate {
        if (warehouseId <= 0) {
            throw new IllegalArgumentException("warehouseId must be positive");
        }
        if (warehouseName == null || warehouseName.isBlank()) {
            throw new IllegalArgumentException("warehouseName must not be blank");
        }
        if (capacityUnits <= 0) {
            throw new IllegalArgumentException("capacityUnits must be positive");
        }
        if (warehouseStockUnits < 0 || productQuantity < 0 || productReservedQuantity < 0) {
            throw new IllegalArgumentException("quantities must be non-negative");
        }
        if (productReservedQuantity > productQuantity) {
            throw new IllegalArgumentException("reserved quantity cannot exceed product quantity");
        }
    }

    public long availableQuantity() {
        return productQuantity - productReservedQuantity;
    }

    public long freeCapacityUnits() {
        return Math.max(0L, capacityUnits - warehouseStockUnits);
    }
}
