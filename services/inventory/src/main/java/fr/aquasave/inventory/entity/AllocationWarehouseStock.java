package fr.aquasave.inventory.entity;

public record AllocationWarehouseStock(int warehouseId, String warehouseName, long capacityUnits,
                                      long warehouseStockUnits, long productQuantity,
                                      long productReservedQuantity) {}
