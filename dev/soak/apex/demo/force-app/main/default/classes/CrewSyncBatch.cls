// Demo batch that fails: simulates an integration sync hitting a bad record.
public with sharing class CrewSyncBatch implements Database.Batchable<Integer> {
    public Iterable<Integer> start(Database.BatchableContext ctx) {
        return new List<Integer>{ 1, 2, 3 };
    }
    public void execute(Database.BatchableContext ctx, List<Integer> scope) {
        throw new CalloutException('Crew roster service returned 503');
    }
    public void finish(Database.BatchableContext ctx) {
    }
}
