package fr.aquasave.inventory.entity;

/** Persistence model for inventory.warehouses, mapped by the JDBC repository. */
public record Warehouse(int id, String name, int capacityUnits) {}
