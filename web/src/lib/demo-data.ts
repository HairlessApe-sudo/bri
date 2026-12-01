import fixture from './demo-fixtures.json';

export type DemoNode = typeof fixture.nodes[number];
export type DemoRecord = typeof fixture.records[number];
export const demoScenario = fixture.scenario;
export const demoNodes: DemoNode[] = fixture.nodes;
export const demoRecords: DemoRecord[] = fixture.records;
export const demoClassifications = fixture.classifications;
export function demoNode(id: string) { return demoNodes.find(node => node.id === id); }
export function demoRecord(id: string) { return demoRecords.find(record => record.id === id); }
