import fr.aquasave.inventory.allocation.*;
import java.util.*;

/** Numeric, bounded stdin adapter. No database or application context. */
public final class Twin {
    record Site(int id, long capacity, long occupied) {}
    record Line(int product, int site, long physical, long reserved) {}
    record Event(int day, int product, int quantity) {}
    record Delivery(int day, int product, int site, int quantity) {}
    record Plan(AllocationStrategyType strategy, List<Delivery> deliveries) {}

    static final class Cell {
        final Line initial;
        long stock, served, received, lost, outages, critical;
        Cell(Line line) { initial=line; stock=line.physical; }
        long free() { return stock-initial.reserved; }
    }

    static void run(int index, int days, List<Site> sites, List<Line> lines,
                    List<Event> events, Set<Integer> closed, int start, int duration,
                    SmartStockScoring scoring, Plan plan, StringBuilder output) {
        var engine = new AllocationEngine();
        var state = new TreeMap<Integer,Map<Integer,Cell>>();
        var used = new HashMap<Integer,Long>();
        for (var site:sites) used.put(site.id,site.occupied);
        for (var line:lines) state.computeIfAbsent(line.product,k->new TreeMap<>()).put(line.site,new Cell(line));
        int cursor=0;
        for(int d=1;d<=days;d++) {
            boolean outage=d>=start && d<start+duration;
            for(var drop:plan.deliveries) if(drop.day==d) {
                var cell=state.get(drop.product).get(drop.site);
                var site=sites.stream().filter(s->s.id==drop.site).findFirst().orElseThrow();
                long accepted=outage && closed.contains(site.id)?0:Math.min(drop.quantity,site.capacity-used.get(site.id));
                cell.received+=accepted;
                cell.lost+=drop.quantity-accepted;
                cell.stock+=accepted;
                used.merge(site.id,accepted,Long::sum);
            }
            int requests=0, filled=0, wanted=0;
            while(cursor<events.size() && events.get(cursor).day==d) {
                var event=events.get(cursor++);
                requests++;
                wanted+=event.quantity;
                var cells=state.get(event.product);
                var candidates=new ArrayList<AllocationCandidate>();
                for(var site:sites) if(!outage || !closed.contains(site.id)) {
                    var c=cells.get(site.id);
                    candidates.add(new AllocationCandidate(site.id,"W"+site.id,site.capacity,used.get(site.id),
                            c.stock,c.initial.reserved));
                }
                var decision=engine.allocate(new AllocationRequest(event.product,event.quantity),plan.strategy,
                        candidates,scoring.weights(),scoring.criticalThreshold());
                var id=decision.selectedWarehouseId();
                if(id==null) continue;
                var c=cells.get(id);
                long before=c.free();
                if(before<event.quantity) throw new IllegalStateException("oversell");
                // Threshold fixed against the captured physical stock, even after dispatch.
                double threshold=c.initial.physical*scoring.criticalThreshold();
                c.stock-=event.quantity;
                c.served+=event.quantity;
                used.merge(id,-(long)event.quantity,Long::sum);
                if(c.free()==0) c.outages++;
                if(before>threshold && c.free()<=threshold) c.critical++;
                filled++;
            }
            output.append(index+" "+d+" "+requests+" "+filled+" "+wanted+"\n");
            for(var product:state.values()) for(var c:product.values()){
                var line=c.initial;
                if(c.free()<0) throw new IllegalStateException("negative");
                output.append(line.product+" "+line.site+" "+c.stock+" "+c.served+" "+c.received+" "
                        +c.lost+" "+c.outages+" "+c.critical+" "+used.get(line.site)+"\n");
                c.served=c.received=c.lost=c.outages=c.critical=0;
            }
        }
    }

    public static void main(String[] args) {
        var in=new Scanner(System.in).useLocale(Locale.ROOT);
        int days=in.nextInt(), count=in.nextInt(), products=in.nextInt(), start=in.nextInt(), duration=in.nextInt();
        var sites=new ArrayList<Site>();
        var closed=new HashSet<Integer>();
        for(int i=0;i<count;i++){
            int id=in.nextInt();
            sites.add(new Site(id,in.nextLong(),in.nextLong()));
            if(in.nextInt()==1) closed.add(id);
        }
        var lines=new ArrayList<Line>();
        for(int i=0;i<count*products;i++) lines.add(new Line(in.nextInt(),in.nextInt(),in.nextLong(),in.nextLong()));
        var scoring=new SmartStockScoring(new ScoringWeights(in.nextDouble(),in.nextDouble(),in.nextDouble(),
                in.nextDouble(),in.nextDouble(),in.nextDouble()),in.nextDouble());
        var events=new ArrayList<Event>();
        for(int n=in.nextInt();n>0;n--) events.add(new Event(in.nextInt(),in.nextInt(),in.nextInt()));
        var output=new StringBuilder();
        int plans=in.nextInt();
        for(int i=0;i<plans;i++){
            var strategy=AllocationStrategyType.valueOf(in.next());
            var drops=new ArrayList<Delivery>();
            for(int n=in.nextInt();n>0;n--) drops.add(new Delivery(in.nextInt(),in.nextInt(),in.nextInt(),in.nextInt()));
            run(i,days,sites,lines,events,closed,start,duration,scoring,new Plan(strategy,drops),output);
        }
        System.out.print(output);
    }
}
