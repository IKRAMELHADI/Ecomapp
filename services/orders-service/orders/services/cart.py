"""One priced basket, one payment. Network calls are outside SQL transactions."""
from dataclasses import replace
from datetime import timedelta, timezone
from uuid import UUID
from orders.clients.business import ProductNotFound, ProductArchived
from orders.services.errors import OrderError, StockRejected, DependencyUnavailable


def workday(start, days):
    date = start.astimezone(timezone.utc).date()
    while days:
        date += timedelta(days=1)
        if date.weekday() < 5:
            days -= 1
    return date.isoformat()


def lines_of(data, stage):
    if "items" in data:
        return data["items"]
    state = {"confirmed":"confirmed","cancelled":"restored","released":"released","created":"pending",
             "stock_rejected":"unavailable","refund_processing":"confirmed",
             "stock_restoration_processing":"confirmed","expired":"released"}.get(stage,"reserved")
    return [dict(data,product_name=data.get("catalog_product_name","Article"),reservation_status=state)]


def visible(line):
    return {**{k:line[k] for k in ("product_id","quantity","unit_price_cents","product_name","reservation_status")},
            "line_total_cents":line["quantity"]*line["unit_price_cents"]}


def summary(data, stage, status, created, updated):
    items = [visible(l) for l in lines_of(data,stage)]
    payment = "pending"
    if stage in ("confirmed","payment_succeeded","refund_processing"):
        payment = "succeeded"
    elif stage in ("released","payment_failed"):
        payment = "failed"
    elif stage in ("stock_restoration_processing","cancelled"):
        payment = "refunded"
    elif stage in ("stock_rejected","created","expired"):
        payment = "not_started"
    delivery = {"paid":"À préparer","preparing":"Préparation","shipped":"Expédiée",
                "out_for_delivery":"En livraison","delivered":"Livrée",
                "cancelled":"Annulée","payment_failed":"Non expédiée",
                "cancellation_requested":"Suspendue","cancellation_in_progress":"Suspendue"}.get(status,"En attente")
    estimate = status in ("awaiting_payment","paid","preparing","shipped","out_for_delivery")
    return dict(items=items,subtotal_cents=sum(i["line_total_cents"] for i in items),shipping_cents=0,
                payment_status=payment,payment_method={"demo_card_accepted":"Carte •••• 4242",
                "demo_card_declined":"Carte •••• 0002"}.get(data.get("demo_token")),
                delivery=dict(method="Livraison standard",status=delivery,updated_at=updated or created,
                              earliest=workday(created,3) if estimate else None,
                              latest=workday(created,5) if estimate else None))


def event_lines(order):
    return [{k:v for k,v in visible(l).items() if k!="reservation_status"} for l in order.request["items"]]


def as_line(order,line):
    return replace(order,request={**line,"warehouse_id":None,
                   "line_key":f"orders-line-{order.order_id}-{line['product_id']}"},
                   reservation_id=UUID(line["reservation_id"]) if line.get("reservation_id") else None)


def finish_lines(inventory, repo, order, target):
    for line in order.request["items"]:
        if line["reservation_status"] == target:
            continue
        if target=="released" and line["reservation_status"] in ("unavailable","pending"):
            continue
        try:
            if target=="restored":
                inventory.restore(as_line(order,line),order.request["cancel_key"]+"-"+str(line["product_id"]))
            else:
                inventory.finish(as_line(order,line),target=="confirmed",order.correlation_id)
        except DependencyUnavailable:
            order.request["interrupted_product_id"]=line["product_id"]
            repo.update_request(order.idempotency_key,order.request)
            raise
        order.request.pop("interrupted_product_id",None)
        line["reservation_status"]=target
        repo.checkpoint(order,line)


def create_cart(runtime, repo, body, key, correlation, order):
    fresh = order is None
    if fresh:
        if not repo.validate_customer(body["customer_id"]):
            raise OrderError(404,"Client introuvable.")
        lines=[]
        for item in body["items"]:
            try:
                validated=runtime.catalog.validate_product(item["product_id"],correlation)
            except (ProductNotFound, ProductArchived):
                raise OrderError(409,"Article indisponible.",product_id=item["product_id"]) from None
            if validated.validated_price_cents!=item["unit_price_cents"]:
                raise OrderError(409,"Prix du catalogue modifié. Actualisez le panier.",product_id=item["product_id"])
            lines.append(dict(item,product_name=validated.product.name,reservation_status="pending"))
        with repo.connection.transaction():
            order=repo.create_cart(key,{**body,"items":lines,"original":body,"deferred":True},correlation)
            repo.write_outbox("order_created",order.order_id,correlation,dict(order_id=order.order_id,
                customer_id=body["customer_id"],currency="EUR",items=event_lines(order),total_cents=order.total_cents))
    elif order.request.get("original") != body:
        raise OrderError(409,"Cette clé correspond à un autre panier.")
    if order.stage=="created":
        for line in order.request["items"]:
            if line["reservation_status"]=="unavailable":
                break
            if line["reservation_status"]!="pending":
                continue
            try:
                result=runtime.inventory.reserve(as_line(order,line),correlation)
            except StockRejected:
                line["reservation_status"]="unavailable"
                repo.checkpoint(order,line)
                break
            except DependencyUnavailable:
                order.request["interrupted_product_id"]=line["product_id"]
                repo.update_request(key,order.request)
                raise
            order.request.pop("interrupted_product_id",None)
            line.update(reservation_id=str(result.id),allocation_strategy=result.allocation_strategy,
                        reservation_status="reserved")
            repo.checkpoint(order,line)
        if any(l["reservation_status"]=="unavailable" for l in order.request["items"]):
            finish_lines(runtime.inventory,repo,order,"released")
            with repo.connection.transaction():
                order=repo.advance(order,"stock_rejected",status="cancelled")
                repo.write_outbox("order_failed",order.order_id,correlation,dict(order_id=order.order_id,
                    currency="EUR",total_cents=order.total_cents,status="cancelled",reason="stock_rejected",
                    items=event_lines(order)))
        else:
            order=repo.advance(order,"awaiting_payment",status="awaiting_payment")
    if order.stage=="stock_rejected":
        rejected=next(l for l in order.request["items"] if l["reservation_status"]=="unavailable")
        raise OrderError(409,rejected["product_name"]+" indisponible pour cette quantité. Réservations libérées.",
                         stage=order.stage,product_id=rejected["product_id"],order_id=order.order_id)
    return order,fresh
