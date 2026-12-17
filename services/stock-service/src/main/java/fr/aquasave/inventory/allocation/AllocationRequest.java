package fr.aquasave.inventory.allocation;

public record AllocationRequest(int productId, int quantity) {
    public AllocationRequest {
        if (productId <= 0) {
            throw new IllegalArgumentException("productId must be positive");
        }
        if (quantity <= 0) {
            throw new IllegalArgumentException("quantity must be positive");
        }
    }
}
