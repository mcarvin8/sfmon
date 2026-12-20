// Queues and groups for the tech-debt panels: one empty queue per object,
// one Case queue with no open cases, one empty public group.
List<Group> gs = new List<Group>{
    new Group(Name = 'Soak Empty Case Queue', DeveloperName = 'Soak_Empty_Case_Queue', Type = 'Queue'),
    new Group(Name = 'Soak Empty Lead Queue', DeveloperName = 'Soak_Empty_Lead_Queue', Type = 'Queue'),
    new Group(Name = 'Soak Empty Group', DeveloperName = 'Soak_Empty_Group', Type = 'Regular')
};
insert gs;
insert new List<QueueSobject>{
    new QueueSobject(QueueId = gs[0].Id, SobjectType = 'Case'),
    new QueueSobject(QueueId = gs[1].Id, SobjectType = 'Lead')
};
