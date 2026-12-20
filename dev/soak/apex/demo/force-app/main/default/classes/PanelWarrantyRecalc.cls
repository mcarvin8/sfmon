// Demo batch: recalculates panel warranty data. Burns some CPU per chunk so jobs
// stay queued long enough to show up in the Apex flex queue.
public with sharing class PanelWarrantyRecalc implements Database.Batchable<Integer>, Database.Stateful {
    public Iterable<Integer> start(Database.BatchableContext ctx) {
        List<Integer> items = new List<Integer>();
        for (Integer i = 0; i < 20; i++) {
            items.add(i);
        }
        return items;
    }
    public void execute(Database.BatchableContext ctx, List<Integer> scope) {
        Long until = System.currentTimeMillis() + 4000;
        Integer spin = 0;
        while (System.currentTimeMillis() < until) {
            spin++;
        }
    }
    public void finish(Database.BatchableContext ctx) {
    }
}
