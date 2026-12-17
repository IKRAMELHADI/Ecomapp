import fr.aquasave.inventory.allocation.*;
import java.util.*;
import java.io.*;
import java.nio.file.*;

/** Single-thread microbenchmark. Fixed data design, no Spring, no database, no network. */
public class SmartStockBenchmark {
    static final AllocationEngine ENGINE = new AllocationEngine();
    static final int W=5, P=20;
    static final String[] NAMES={"uniform","hotspot","uneven","scarcity","critical","scale"};
    static final String[] SITES={"A","B","C","D","E"};
    static final AllocationStrategyType[] TYPES=AllocationStrategyType.values();
    static final ScoringWeights WEIGHTS=ScoringWeights.defaults();
    static volatile long sink;

    static long percentile(long[] ns,double p) {
        return ns[(int)Math.ceil(ns.length*p)-1];
    }

    static void run(PrintWriter out,int scenario,int n,int seed,AllocationStrategyType type) {
        var random=new SplittableRandom(2026121600L+seed+100L*scenario+n*1000L);
        int products=scenario==5 ? n/50 : P;
        int[][] physical=new int[products][W],reserved=new int[products][W];
        long[] totals=new long[W];
        int initial=0,base=scenario==5 ? 46 : 46*(n/1000);
        for(int p=0;p<products;p++) for(int w=0;w<W;w++){
            double factor=switch(scenario){
                case 2 -> new double[]{0.2,0.3,0.6,1.3,2.6}[w];
                case 3 -> 0.60;
                default -> 1.0;
            };
            int q=physical[p][w]=(int)Math.round(base*factor*random.nextDouble(.8,1.2));
            reserved[p][w]=(int)(q*(scenario==4 ? random.nextDouble(.70,.90) : random.nextDouble(0,.15)));
            initial+=q-reserved[p][w];
            totals[w]+=q;
        }
        long capacity=Arrays.stream(totals).max().orElseThrow()*5/4;
        var requests=new AllocationRequest[n];
        for(int i=0;i<n;i++){
            int p=scenario==1 && random.nextDouble()<.8 ? random.nextInt(2) : random.nextInt(products);
            requests[i]=new AllocationRequest(p+1,random.nextInt(1,7));
        }
        long[] ns=new long[n];
        int accepted=0,empty=0,crossed=0,oversold=0;
        long start=System.nanoTime();
        for(int i=0;i<n;i++){
            var request=requests[i];
            int p=request.productId()-1;
            var input=new ArrayList<AllocationCandidate>(W);
            for(int w=0;w<W;w++) input.add(new AllocationCandidate(w+1,SITES[w],capacity,totals[w],
                physical[p][w],reserved[p][w]));
            long t=System.nanoTime();
            var decision=ENGINE.allocate(request,type,input,WEIGHTS);
            ns[i]=System.nanoTime()-t;
            if(decision.selectedWarehouseId()==null) continue;
            int w=decision.selectedWarehouseId()-1;
            int before=physical[p][w]-reserved[p][w], after=before-request.quantity();
            if(after<0){oversold++; continue;}
            reserved[p][w]+=request.quantity();
            accepted++;
            if(after==0) empty++;
            if(before*5>physical[p][w] && after*5<=physical[p][w]) crossed++;
        }
        long elapsed=System.nanoTime()-start;
        double imbalance=0;
        for(int p=0;p<products;p++){
            int sum=0; double square=0;
            for(int w=0;w<W;w++){
                int a=physical[p][w]-reserved[p][w];
                sum+=a; square+=(double)a*a;
            }
            if(sum>0) imbalance+=Math.sqrt(Math.max(0,W*square/(sum*(double)sum)-1));
        }
        sink+=accepted;
        Arrays.sort(ns);
        if(out!=null) out.printf(Locale.ROOT,"%s,%d,%d,%s,%d,%d,%d,%d,%.6f,%.6f,%d,%d,%.8f,%d,%d,%d,%d,%.3f%n",
            NAMES[scenario],n,seed,type,products,initial,accepted,n-accepted,100.0*accepted/n,
            100.0*(n-accepted)/n,empty,crossed,imbalance/products,oversold,
            percentile(ns,.5),percentile(ns,.95),percentile(ns,.99),n*1e9/elapsed);
    }

    public static void main(String[] args) throws IOException {
        for(int i=0;i<3;i++) for(var type:TYPES) run(null,0,10000,100+i,type);
        try(var out=new PrintWriter(Files.newBufferedWriter(Path.of(args[0])))){
            out.println("scenario,n,seed,strategy,products,initial_available,accepted,rejected,success_pct,rejection_pct,stockouts,critical_crossings,cv,oversold,p50_ns,p95_ns,p99_ns,decisions_s");
            for(int n:new int[]{1000,10000,100000}) for(int s=0;s<NAMES.length;s++) {
                for(int seed=0;seed<10;seed++) for(int k=0;k<3;k++)
                    run(out,s,n,seed,TYPES[(seed+s+k)%3]);
                out.flush();
                if(out.checkError()) throw new IOException("CSV write failed");
                System.out.println(NAMES[s]+" "+n);
            }
        }
    }
}
