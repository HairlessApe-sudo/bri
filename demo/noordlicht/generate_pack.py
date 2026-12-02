"""Reproducible, entirely fictional offline knowledge pack; stdlib only."""
from pathlib import Path
import csv
import hashlib
import io
import json
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZipInfo, ZIP_STORED

ROOT = Path(__file__).resolve().parent
HEADERS = ['document_id', 'section', 'knowledge', 'related_document_ids', 'responsible_unit', 'effective_date', 'review_date', 'fictional_notice']
# Topic identifiers are content labels, NOT live catalogue or application IDs.
DOCS = [
('NL-01','Organisation responsibilities','governance','org-noordlicht-root',[
('Mandate','The fictional director of Publieke Dienstverlening owns service outcomes; Beleid en Bestuur owns policy interpretation. Informatiebeheer owns information quality and integration advice, not benefit decisions.','NL-02;NL-12'),
('Escalation','Dienstverleningsbeleid records process exceptions weekly; Beleidsadvies decides policy ambiguities within five working days. The director resolves resource conflicts at the monthly portfolio meeting.','NL-03;NL-10'),
('Boundary','The existing supports relationship from Informatiebeheer to Beleidsadvies does not grant knowledge access. All exact unit scopes require separate authorised checks.','NL-06;NL-14')]),
('NL-02','Social support service policy','policy','org-noordlicht-policy-team',[
('Access','Fictional support policy SP-2026-01 keeps telephone and assisted-desk routes alongside digital intake. No applicant is refused solely for not using the portal. This is invented policy, not legal advice.','NL-03;NL-09'),
('Assessment','A human case officer assesses eligibility and records reasons. Automated completeness hints may request missing information but may not rank vulnerability or decide entitlement.','NL-07;NL-08'),
('Service target','For the 2027 pilot target 90 percent first contact within five working days, measured from receipt across every channel; receipt time must never reset on transfer.','NL-04;NL-16')]),
('NL-03','Intake and exception process','process','org-noordlicht-public-team',[
('Receipt','Create one reference per request in Lantern Case; record original receipt and channel. Search for duplicates before creating a second reference. No resident-level data belongs in this pack.','NL-02;NL-06'),
('Triage','Check completeness within two working days, assign a human owner, and retain assisted contact. Escalate unresolved policy questions to Beleidsadvies after five working days.','NL-01;NL-10'),
('Continuity','If the integration is unavailable, use the controlled queue with receipt timestamp and owner; reconcile within one working day after restoration. Never send cases to an unapproved spreadsheet service.','NL-08;NL-15')]),
('NL-04','September baseline measurements','measurement','org-noordlicht-public-team',[
('Volume','September 2026 measured 1200 requests: 720 digital, 300 telephone and 180 assisted desk. These are aggregate invented counts, not people or case records.','NL-02;NL-16'),
('Timeliness','960 of 1200 requests received first contact within five working days: 80 percent. Pilot target 90 percent at the same volume means 1080 timely contacts, a gap of 120.','NL-09;NL-11'),
('Rework','180 requests needed duplicate entry; 120 of these were digital and 60 assisted-channel transfers. The pilot target is at most 60 duplicate entries per 1200 requests.','NL-07;NL-16')]),
('NL-05','Historical portfolio decisions','decision','org-noordlicht-policy',[
('DEC-2026-04','On 2026-09-15 the fictional portfolio board rejected a full case-platform replacement for 2027: migration risk and training effort exceeded the available envelope. Keep Lantern Case as system of record.','NL-06;NL-11'),
('DEC-2026-07','On 2026-10-20 the board reserved EUR 90000 for a conditional integration pilot, not a procurement award or approval to process personal data. Privacy and accessibility gates remain open.','NL-07;NL-08'),
('Reconsideration','Reconsider replacement only if the pilot cannot preserve receipt timestamps or supported export. Director decision on 2027-03-31 must use NL-16 evidence, not supplier promises.','NL-13;NL-16')]),
('NL-06','Application landscape','landscape','org-noordlicht-information',[
('APP-LANTERN','Lantern Case is the fictional system of record for requests and human assessments. Dienstverleningsbeleid is business owner; Informatiebeheer maintains the interface inventory.','NL-01;NL-03'),
('APP-BRIDGE','Bridge Portal collects digital intake; it currently requires manual re-entry into Lantern Case. Proposed connection INT-01 transfers only approved intake fields and original receipt timestamp.','NL-04;NL-07'),
('APP-COMPASS','Compass Reports receives aggregate weekly counts, not individual case narratives. No new supplier connection may bypass the approved interface and privacy assessment. These APP labels are not BRI IDs.','NL-08;NL-14')]),
('NL-07','Software request INT-01','request','org-noordlicht-information',[
('Need','Connect Bridge Portal to Lantern Case to reduce duplicate entries from 180 to at most 60 per 1200 requests without removing assisted routes. Keep human decisions and original timestamps.','NL-02;NL-04'),
('Acceptance','Demonstrate duplicate prevention on replay; preserve receipt times through outage recovery; provide accessible correction and supported export. Use fabricated test cases only until separate privacy approval.','NL-03;NL-08'),
('Excluded','No vulnerability scoring, automatic entitlement decisions or full replacement. EUR 60000 build estimate is conditional; request is not an executed purchase or production integration.','NL-05;NL-11')]),
('NL-08','Pilot risk register','risk','org-noordlicht-information',[
('R-01','Privacy leakage: likelihood 3 impact 5 on a fictional 1-to-5 scale. Minimise transferred fields, prohibit case text in reporting, require privacy-owner approval before personal-data processing. Owner Informatiebeheer.','NL-06;NL-14'),
('R-02','Channel exclusion: likelihood 3 impact 4. Director must verify telephone and desk intake remain available and separately measure timeliness for each channel before expansion.','NL-02;NL-16'),
('R-03','Timestamp loss or replay duplicates: likelihood 4 impact 4. Block launch until replay and restore tests pass; process owner reconciles the controlled queue. Residual risk is not yet accepted.','NL-03;NL-07')]),
('NL-09','Strategic objectives 2027','strategy','org-noordlicht-root',[
('OBJ-01','Raise five-working-day first contact from 80 to 90 percent at a comparable 1200-request volume while retaining every intake channel. Counts alone do not prove equitable service.','NL-04;NL-16'),
('OBJ-02','Reduce duplicate entry from 180 to at most 60 per 1200 requests. Improve information quality before considering case-platform replacement.','NL-05;NL-07'),
('OBJ-03','Stay within EUR 90000 pilot envelope and evidence privacy, accessibility and continuity controls before expansion. Do not trade away these controls to meet the calendar.','NL-08;NL-11')]),
('NL-10','Public services department plan','plan','org-noordlicht-public',[
('Capacity','Allocate two process specialists at 0.2 FTE each January through March 2027, total 0.4 FTE for the quarter. Existing staffing absorbs this time; no cash savings are claimed.','NL-11;NL-12'),
('Milestones','By 2027-01-15 map assisted routes; by 2027-02-15 complete staff rehearsal using synthetic cases; by 2027-03-15 deliver channel-level pilot evidence if launch gates clear.','NL-03;NL-16'),
('Escalation','If staff cover falls below the reserved 0.4 FTE, reduce pilot volume before reducing assisted service. Director owns any schedule change and records it against DEC-2026-07.','NL-05;NL-08')]),
('NL-11','Budget and option comparison','finance','org-noordlicht-policy',[
('Pilot budget','Conditional EUR 90000 envelope comprises EUR 60000 integration build, EUR 15000 accessibility testing and EUR 15000 contingency. Internal 0.4 FTE process capacity is separate, not included as cash.','NL-07;NL-10'),
('Option A','Continue manual re-entry: EUR 0 incremental project spend but baseline 180 duplicate entries persists; no evidence it closes the 120-contact timeliness gap.','NL-04;NL-09'),
('Option B and C','Pilot integration fits EUR 90000 conditionally and preserves Lantern Case. Full replacement estimate EUR 240000 exceeds envelope by EUR 150000 and requires an uncosted migration; it is deferred.','NL-05;NL-13')]),
('NL-12','Information management department plan','plan','org-noordlicht-information',[
('Ownership','Information Manager maintains INT-01 field mapping and APP inventory; policy team approves meaning of eligibility fields; public-services owner approves operational exceptions. Technical mapping cannot change policy.','NL-01;NL-06'),
('Milestones','Complete field inventory by 2027-01-15 and synthetic replay/restore tests by 2027-02-01. Provide privacy and accessibility evidence to director before any live pilot decision.','NL-07;NL-08'),
('Dependency','Do not promise a 2027-02-15 launch: rehearsal may proceed using fabricated cases while live launch is withheld pending the separate governance approvals.','NL-10;NL-14')]),
('NL-13','Lessons from earlier channel trial','lessons','org-noordlicht-public-team',[
('LL-01','A fictional June 2026 trial measured only portal submissions and appeared faster because telephone requests were omitted. The September baseline deliberately includes all 1200 requests.','NL-04;NL-16'),
('LL-02','A simulated interface retry created duplicate requests when receipt keys were regenerated. INT-01 must retain a stable submission key and demonstrate idempotent replay before launch.','NL-03;NL-07'),
('LL-03','An earlier business case counted staff hours as immediate cash savings. This plan separates 0.4 FTE staff capacity from the EUR 90000 cash envelope; no headcount saving is assumed.','NL-10;NL-11')]),
('NL-14','Information governance and release gates','governance','org-noordlicht-information',[
('Knowledge scope','All 16 files are fictional internal-demo candidates, not published policy. Responsible unit expresses ownership, not authority to upload, read, validate or publish. Catalogue mappings require operator approval.','NL-01;NL-08'),
('Separation','A proposer submits; a different authorised reviewer checks evidence and metadata. Validation is not publication. Record and version access checks remain separate from any publication decision.','NL-15;NL-16'),
('Gate','No hosted seed, account grant, database write or production pilot is authorised by this pack. Verify exact live unit mappings and supported workflow availability first; otherwise stop at offline evidence.','NL-06;NL-12')]),
('NL-15','Continuity and review checklist','process','org-noordlicht-public-team',[
('Before pilot','Rehearse outage, duplicate replay and assisted routing using synthetic cases; attach original and extracted checksums to the reviewer record. Reject timestamp resets even if throughput improves.','NL-03;NL-07'),
('Review','Reviewer checks NL-11 budget arithmetic, NL-04 denominator and NL-08 unresolved controls. A different actor must decide; self-review is not an acceptable shortcut.','NL-11;NL-14'),
('After restore','Reconcile queue entries to Lantern Case within one working day, sample each channel, and retain discrepancy evidence. Escalate unresolved discrepancies before counting requests as completed.','NL-03;NL-16')]),
('NL-16','Director decision and measurement brief','decision-support','org-noordlicht-policy-team',[
('Director question','Should the director authorise the conditional EUR 90000 INT-01 pilot rather than continue re-entry or pursue EUR 240000 replacement? Cite budget, capacity, historical decisions and unresolved controls.','NL-05;NL-08;NL-10;NL-11'),
('Information Manager question','Which application interfaces, owners and data-quality controls must be ready before INT-01 can reduce duplicate entry without losing receipt provenance or assisted access?','NL-01;NL-03;NL-06;NL-07;NL-12'),
('Evidence threshold','At 2027-03-31 compare equivalent 1200-request cohorts: at least 1080 timely first contacts and at most 60 duplicate entries. Report channel denominators and timeliness, outage discrepancies and actual spend separately.','NL-04;NL-09;NL-13'),
('Recommendation limits','Recommend a gated pilot only if privacy, accessibility, replay and continuity evidence passes and capacity is reserved. Otherwise defer launch; neither this document nor an AI summary approves expenditure or processing.','NL-08;NL-14;NL-15')]),
]

def workbook(rows):
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    sheet_rows = []
    for r, row in enumerate(rows, 1):
        cells = ''.join(f'<c r="{chr(65+c)}{r}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>' for c, v in enumerate(row))
        sheet_rows.append(f'<row r="{r}">{cells}</row>')
    parts = {
        '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        '_rels/.rels': f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml': f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets><sheet name="Knowledge" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        'xl/worksheets/sheet1.xml': f'<worksheet xmlns="{ns}"><dimension ref="A1:H{len(rows)}"/><sheetData>{"".join(sheet_rows)}</sheetData></worksheet>',
    }
    out = io.BytesIO()
    with ZipFile(out, 'w') as archive:
        for name, value in sorted(parts.items()):
            info = ZipInfo(name, (2026, 12, 1, 0, 0, 0))
            info.compress_type = ZIP_STORED
            archive.writestr(info, value.encode())
    return out.getvalue()

def build(output=ROOT):
    output = Path(output)
    files = output / 'documents'
    files.mkdir(parents=True, exist_ok=True)
    manifest = []
    for number, (doc, title, classification, unit, sections) in enumerate(DOCS, 1):
        extension = 'csv' if number % 2 else 'xlsx'
        rows = [HEADERS] + [[doc, section, text, related, unit, '2026-12-01', '2027-03-31', 'Entirely fictional Noordlicht demonstration'] for section, text, related in sections]
        if extension == 'csv':
            stream = io.StringIO(newline='')
            csv.writer(stream, lineterminator='\n').writerows(rows)
            content = stream.getvalue().encode('utf-8')
        else:
            content = workbook(rows)
        filename = f'{doc.lower()}.{extension}'
        (files / filename).write_bytes(content)
        manifest.append({'document_id': doc, 'path': 'documents/' + filename, 'format': extension, 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest(), 'responsible_unit': unit, 'classification_label': classification, 'catalogue_mapping': 'requires_operator_authorised_catalogue', 'proposed_metadata_template': {'version': 1, 'primary_classification_id': 'operator-mapping-required', 'additional_classification_ids': [], 'title': title, 'description': f'Entirely fictional Noordlicht knowledge: {title.lower()}. Not approved or published.', 'effective_date': '2026-12-01', 'review_date': '2027-03-31', 'expiry_date': None}})
    assert len(manifest) == len({x['document_id'] for x in manifest}) == len({x['sha256'] for x in manifest}) == 16
    (output / 'manifest.json').write_text(json.dumps({'synthetic_only': True, 'tenant_fixture_id': 'tenant-synth-noordlicht', 'ingestion_order': [x['document_id'] for x in manifest], 'documents': manifest}, indent=2) + '\n')
    return manifest

if __name__ == '__main__':
    print(json.dumps({'generated': len(build())}))
