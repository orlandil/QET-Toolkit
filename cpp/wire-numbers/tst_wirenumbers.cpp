// SPDX-License-Identifier: GPL-2.0-or-later
// Written with Claude (Anthropic).
#include "wirenumbers.h"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QtTest>

using namespace WireNumbers;

/**
	The rules one by one on small folios, then the folios of cases.json,
	where the expected result was written by the Python program.
*/
class tst_WireNumbers : public QObject
{
	Q_OBJECT

	const SymbolKind O = SymbolKind::Other, T = SymbolKind::Terminal, R = SymbolKind::Report;

	static Wire wire(const char *number, End a, End b, double length = 100, bool visible = true)
	{
		return {QString::fromLatin1(number), a, b, length, visible};
	}

	private slots:
		void oneNumberWithoutTerminals()
		{
			// Three coils on the same common: the longest wire keeps it
			const auto c = tidy({O, O, O, O}, {
				wire("0V", {0, 0}, {1, 0}, 50), wire("0V", {1, 0}, {2, 0}, 90), wire("0V", {2, 0}, {3, 0}, 50)});
			QCOMPARE(c.hide, QVector<int>({0, 2}));
			QVERIFY(c.show.isEmpty());
		}

		void oneNumberAtEachReport()
		{
			// report - coil - coil - report: the wire between the coils is not needed
			const auto c = tidy({R, O, O, R}, {
				wire("24", {0, 0}, {1, 0}), wire("24", {1, 0}, {2, 0}), wire("24", {2, 0}, {3, 0})});
			QCOMPARE(c.hide, QVector<int>({1}));
		}

		void everyWireWhereTheNumberChanges()
		{
			// The terminal has 5 on one side and 6 on the other
			const auto c = tidy({O, T, O, O}, {
				wire("5", {0, 0}, {1, 0}), wire("6", {1, 1}, {2, 0}), wire("6", {1, 1}, {3, 0})});
			QVERIFY(c.hide.isEmpty());
			QVERIFY(c.show.isEmpty());
		}

		void missingNumberIsShown()
		{
			const auto c = tidy({O, T}, {wire("7", {0, 0}, {1, 0}, 100, false)});
			QCOMPARE(c.show, QVector<int>({0}));
			QVERIFY(c.hide.isEmpty());
		}

		void otherNumbersAndEmptyOnesAreLeftAlone()
		{
			const auto c = tidy({O, O, O}, {
				wire("1", {0, 0}, {1, 0}), wire("2", {1, 1}, {2, 0}), wire("", {0, 1}, {2, 1}, 100, false)});
			QVERIFY(c.hide.isEmpty());
			QVERIFY(c.show.isEmpty());
		}

		void sameResultAsThePythonProgram_data()
		{
			QTest::addColumn<QJsonObject>("folio");
			QFile file(QStringLiteral(CASES));
			QVERIFY(file.open(QIODevice::ReadOnly));
			const auto cases = QJsonDocument::fromJson(file.readAll()).array();
			QVERIFY(!cases.isEmpty());
			for (const auto &v : cases)
				QTest::newRow(qPrintable(v.toObject()["name"].toString())) << v.toObject();
		}

		void sameResultAsThePythonProgram()
		{
			QFETCH(QJsonObject, folio);
			QVector<SymbolKind> symbols;
			for (const QChar c : folio["symbols"].toString())
				symbols << (c == 'T' ? T : c == 'R' ? R : O);
			QVector<Wire> wires;
			const auto list = folio["wires"].toArray();
			for (const auto &v : list) {
				const auto w = v.toArray();
				wires << Wire{w[0].toString(), {w[1].toInt(), w[2].toInt()}, {w[3].toInt(), w[4].toInt()},
							  w[5].toDouble(), w[6].toInt() != 0};
			}
			auto indexes = [&folio](const char *name) {
				QVector<int> r;
				const auto a = folio[QLatin1String(name)].toArray();
				for (const auto &v : a)
					r << v.toInt();
				return r;
			};
			const Changes c = tidy(symbols, wires);
			QCOMPARE(c.hide, indexes("hide"));
			QCOMPARE(c.show, indexes("show"));
		}
};

QTEST_GUILESS_MAIN(tst_WireNumbers)
#include "tst_wirenumbers.moc"
