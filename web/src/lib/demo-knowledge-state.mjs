export function filterKnowledge(records, filters = {}) {
 const keyword = (filters.keyword || '').trim().toLowerCase();
 return records.filter(record => (!keyword || [record.title,record.description,record.content,record.source].join(' ').toLowerCase().includes(keyword)) && (!filters.classification || record.classification === filters.classification) && (!filters.status || record.status === filters.status) && (!filters.unit || record.nodeId === filters.unit));
}
export function validateSubmission(data) {
 const errors = {};
 for (const key of ['title','description','nodeId','classification','source','location','reviewDate','content']) if (typeof data[key] !== 'string' || !data[key].trim()) errors[key] = 'Required for this metadata preview.';
 if (data.source && !/\.(csv|xlsx)$/i.test(data.source.trim())) errors.source = 'Use an illustrative .csv or .xlsx source name.';
 if (data.reviewDate && (!/^\d{4}-\d{2}-\d{2}$/.test(data.reviewDate) || Number.isNaN(Date.parse(data.reviewDate)) || new Date(data.reviewDate).toISOString().slice(0,10) !== data.reviewDate)) errors.reviewDate = 'Enter a valid review date.';
 return errors;
}

export function csvMetadataCell(value) {
 const text = String(value);
 // Quoting alone does not stop spreadsheet formula interpretation.
 const literal = /^[\s]*[=+@-]|^[\t\r\n]/.test(text) ? "'" + text : text;
 return '"' + literal.replaceAll('"', '""') + '"';
}
export function reviewSubmission(record, actor, decision, note) {
 if (!actor || actor.trim() === record.author.trim()) throw new Error('Choose an independent fictional reviewer, not the submitter.');
 if (record.status !== 'Pending review') throw new Error('Only pending submissions can be reviewed.');
 if (!['validate','return'].includes(decision)) throw new Error('Unsupported review decision; publication is held.');
 if (!note?.trim()) throw new Error('A review note is required.');
 const status = decision === 'validate' ? 'Validated' : 'Changes requested';
 return {...record,status,reviewer:actor,history:[...record.history,{date:'Demo session',action:`${status} (local simulation): ${note.trim()}`,actor}]};
}
