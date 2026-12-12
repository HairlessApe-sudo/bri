"""DEMO-13: dates must not be masked as BSN; genuine identifiers must stay protected."""
import itertools
import unittest

from bri.privacy.detection import SignatureDetector, _valid_bsn
from bri.privacy.models import DetectionCategory

BSN = DetectionCategory.BSN


def bsn_spans(text):
    return [text[d.start:d.end] for d in SignatureDetector().detect(text) if d.category is BSN]


def eleven_proof_digits(fmt, **ranges):
    """First value of a layout whose digits pass the BSN 11-proof (deterministic search)."""
    keys = list(ranges)
    for combo in itertools.product(*(ranges[k] for k in keys)):
        value = fmt.format(**dict(zip(keys, combo)))
        if _valid_bsn(''.join(c for c in value if c.isdigit())):
            return value
    raise AssertionError('no 11-proof value found')


class GenuineIdentifiers(unittest.TestCase):
    def test_genuine_bsn_layouts_detected(self):
        for value in ('111222333', '1112.22.333', '111 222 333', '111-222-333', '123456782'):
            self.assertEqual(bsn_spans(f'Klant {value} belde.'), [value], value)

    def test_invalid_bsn_like_values_not_detected(self):
        for value in ('111222334', '123456789', '000000000', '12345678901'):
            self.assertEqual(bsn_spans(f'Referentie {value}.'), [], value)

    def test_labelled_identifier_in_date_layout_stays_protected(self):
        value = eleven_proof_digits('{y}-{m:02d}-{d:02d}', y=range(2000, 2030), m=range(1, 13), d=range(1, 29))
        for label in ('BSN: ', 'bsn ', 'Burgerservicenummer ', 'sofinummer: '):
            self.assertEqual(bsn_spans(label + value), [value], label)


class Dates(unittest.TestCase):
    def test_noordlicht_iso_dates_no_longer_masked(self):
        # Both pass the 11-proof as 8 digits; this was the DEMO-12 false positive.
        self.assertTrue(_valid_bsn('20270331') and _valid_bsn('20261020'))
        text = 'NL-05,DEC-2026-07,"On 2026-10-20 the board reserved EUR 90000",2026-12-01,2027-03-31'
        self.assertEqual(bsn_spans(text), [])

    def test_iso_dates_with_every_separator(self):
        value = eleven_proof_digits('{y}{m:02d}{d:02d}', y=range(2000, 2030), m=range(1, 13), d=range(1, 29))
        y, m, d = value[:4], value[4:6], value[6:]
        for sep in '-. ':
            self.assertEqual(bsn_spans(f'Datum {y}{sep}{m}{sep}{d}.'), [], sep)

    def test_dutch_day_month_year_dates(self):
        value = eleven_proof_digits('{d:02d}{m:02d}{y}', d=range(1, 29), m=range(1, 13), y=range(1990, 2030))
        d, m, y = value[:2], value[2:4], value[4:]
        for sep in '-. ':
            self.assertEqual(bsn_spans(f'Besluit van {d}{sep}{m}{sep}{y}.'), [], sep)

    def test_compact_dates_remain_conservatively_masked(self):
        # 8 contiguous digits can be a historical 8-digit BSN: genuinely ambiguous, so kept.
        self.assertEqual(bsn_spans('Peildatum 20270331'), ['20270331'])

    def test_impossible_or_inconsistent_dates_are_not_exempt(self):
        bad_month = eleven_proof_digits('{y}-{m}-{d:02d}', y=range(2000, 2100), m=('13', '14', '20', '99'), d=range(1, 32))
        self.assertEqual(bsn_spans(bad_month), [bad_month])
        mixed = eleven_proof_digits('{y}-{m:02d}.{d:02d}', y=range(2000, 2030), m=range(1, 13), d=range(1, 29))
        self.assertEqual(bsn_spans(mixed), [mixed])
        out_of_range_year = eleven_proof_digits('{y}-{m:02d}-{d:02d}', y=range(3000, 3100), m=range(1, 13), d=range(1, 29))
        self.assertEqual(bsn_spans(out_of_range_year), [out_of_range_year])

    def test_ambiguous_numbers_follow_the_eleven_proof(self):
        ambiguous = eleven_proof_digits('{a:04d} {b:02d} {c:03d}', a=range(1000, 1100), b=range(10, 20), c=range(100, 200))
        self.assertEqual(bsn_spans(ambiguous), [ambiguous])  # 4-2-3 grouping is a BSN layout

    def test_date_of_birth_detection_unchanged(self):
        found = SignatureDetector().detect('Geboortedatum: 1985-04-12')
        self.assertEqual([d.category for d in found], [DetectionCategory.DATE_OF_BIRTH])


class MixedEvidence(unittest.TestCase):
    def test_dates_kept_and_identifier_masked_in_one_text(self):
        text = 'Besluit 2026-10-20, uiterlijk 31-03-2027; dossier van inwoner 111222333 (peildatum 2027-03-31).'
        self.assertEqual(bsn_spans(text), ['111222333'])


if __name__ == '__main__':
    unittest.main()
