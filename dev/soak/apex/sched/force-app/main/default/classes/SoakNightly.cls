// Scheduled by the soak so the Scheduled Apex Jobs panel has rows. Kept out
// of apex/good: a scheduled class can't be redeployed, and load.ps1 redeploys
// apex/good every hour.
public with sharing class SoakNightly implements Schedulable {
    public void execute(SchedulableContext ctx) {
        System.debug('soak nightly ' + ctx.getTriggerId());
    }
}
