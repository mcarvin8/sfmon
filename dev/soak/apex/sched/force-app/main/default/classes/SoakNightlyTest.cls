@IsTest
private class SoakNightlyTest {
    @IsTest
    static void runs() {
        Test.startTest();
        System.schedule('SoakNightlyTest', '0 0 3 * * ?', new SoakNightly());
        Test.stopTest();
        System.assertEquals(1, [SELECT COUNT() FROM CronTrigger WHERE CronJobDetail.Name = 'SoakNightlyTest']);
    }
}
