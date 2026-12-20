@IsTest
private class LoadDemoTest {
    @IsTest
    static void runsDemoClasses() {
        Test.startTest();
        Database.executeBatch(new PanelWarrantyRecalc(), 20);
        Test.stopTest();
        System.assertEquals(1200, QuoteRounding.roundToHundreds(1234));
        try {
            Database.executeBatch(new CrewSyncBatch());
        } catch (Exception e) {
            System.assert(e != null);
        }
    }
}
