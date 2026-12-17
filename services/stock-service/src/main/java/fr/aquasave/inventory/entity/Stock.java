package fr.aquasave.inventory.entity;

/** Persistence model for inventory.stock, identified by productId and warehouseId. */
public record Stock(int productId, int warehouseId, int quantity, int reservedQuantity) {}
