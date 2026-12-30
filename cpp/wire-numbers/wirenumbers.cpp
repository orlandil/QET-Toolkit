// SPDX-License-Identifier: GPL-2.0-or-later
// Written with Claude (Anthropic), from numeri_fili.py of QET Toolkit.
#include "wirenumbers.h"

#include <QMap>
#include <QSet>
#include <QStringList>

#include <algorithm>
#include <functional>
#include <iterator>
#include <set>
#include <tuple>
#include <utility>

namespace {

using namespace WireNumbers;
using Set = std::set<int>;
using EndKey = std::pair<int, int>;

EndKey key(const End &e) { return {e.symbol, e.point}; }

bool meets(const Set &a, const Set &b)
{
	return std::any_of(a.begin(), a.end(), [&b](int i) { return b.count(i) > 0; });
}

Set common(const Set &a, const Set &b)
{
	Set r;
	std::set_intersection(a.begin(), a.end(), b.begin(), b.end(), std::inserter(r, r.end()));
	return r;
}

Set without(const Set &a, const Set &b)
{
	Set r;
	std::set_difference(a.begin(), a.end(), b.begin(), b.end(), std::inserter(r, r.end()));
	return r;
}

/// The wires of all, split in the sets joined through the given bunches
QVector<Set> connected(const Set &all, const QVector<Set> &bunches)
{
	QMap<int, int> parent;
	for (int i : all)
		parent[i] = i;
	std::function<int(int)> root = [&](int i) {
		return parent[i] == i ? i : parent[i] = root(parent[i]);
	};
	for (const Set &b : bunches)
		for (int i : b)
			parent[root(i)] = root(*b.begin());

	QMap<int, Set> found;
	for (int i : all)
		found[root(i)].insert(i);
	return QVector<Set>(found.cbegin(), found.cend());
}

/// Where a number has to be read: one wire of each set stays visible
struct Places {
	QVector<Set> terminals;
	QVector<Set> reports;
};

/// @param group connected wires with the same number
Places placesOf(const Set &group, const QVector<SymbolKind> &symbols,
				const QVector<Wire> &wires,
				const QMap<int, QSet<QString>> &numbers_at)
{
	QMap<EndKey, Set> at_end;
	for (int i : group) {
		at_end[key(wires[i].first)].insert(i);
		at_end[key(wires[i].second)].insert(i);
	}

	// Wires joined without crossing a symbol: a row
	QMap<int, Set> row_of;
	const auto rows = connected(group, QVector<Set>(at_end.cbegin(), at_end.cend()));
	for (const Set &row : rows)
		for (int i : row)
			row_of[i] = row;

	QMap<int, QVector<Set>> sides_of;
	for (auto it = at_end.cbegin(); it != at_end.cend(); ++it)
		sides_of[it.key().first] << it.value();

	Places places;
	for (auto it = sides_of.cbegin(); it != sides_of.cend(); ++it)
	{
		const int symbol = it.key();
		const QVector<Set> &sides = it.value();
		if (symbols[symbol] == SymbolKind::Report) {
			places.reports += sides;
			continue;
		}
		if (symbols[symbol] != SymbolKind::Terminal)
			continue;

		QSet<QString> others = numbers_at.value(symbol);
		others.remove(wires[*group.begin()].number);
		if (!others.isEmpty())
		{
			// The number changes across the terminal: every wire shows it
			for (const Set &side : sides)
				for (int i : side)
					places.terminals << Set{i};
			continue;
		}

		// A side joined to other terminals is the common one: one number
		// is enough for its whole row
		auto isCommon = [&](const Set &side) {
			if (side.size() > 1)
				return true;
			const Wire &w = wires[*side.begin()];
			for (const End &e : {w.first, w.second})
				if (e.symbol != symbol && symbols[e.symbol] == SymbolKind::Terminal)
					return true;
			return false;
		};
		const auto commons = std::count_if(sides.begin(), sides.end(), isCommon);
		for (const Set &side : sides)
			places.terminals << (isCommon(side) && commons < sides.size()
								 ? row_of[*side.begin()] : side);
	}
	return places;
}

/// Gives each place a wire of its own, as far as possible; the first come first.
/// @param choices for each place its wires, the best first
/// @return the wires given
Set match(const QVector<int> &order, const QVector<QVector<int>> &choices)
{
	QMap<int, int> taken;	// wire -> place
	std::function<bool(int, Set &)> find = [&](int place, Set &seen) {
		for (int wire : choices[place]) {
			if (!seen.insert(wire).second)
				continue;
			if (!taken.contains(wire) || find(taken[wire], seen)) {
				taken[wire] = place;
				return true;
			}
		}
		return false;
	};
	for (int place : order) {
		Set seen;
		find(place, seen);
	}
	const auto keys = taken.keys();
	return Set(keys.begin(), keys.end());
}

/// One pass: the wires that stay visible
/// @param visible shown now
/// @param ready hidden, may be shown
Set choose(const Places &all, const Set &visible, const Set &ready, const QVector<Wire> &wires)
{
	Set usable = visible;
	usable.insert(ready.begin(), ready.end());
	auto usableOf = [&usable](const QVector<Set> &places) {
		QVector<Set> r;
		for (const Set &p : places) {
			const Set q = common(p, usable);
			if (!q.empty())
				r << q;
		}
		return r;
	};
	QVector<Set> terminals = usableOf(all.terminals);
	const QVector<Set> reports = usableOf(all.reports);
	if (terminals.isEmpty() && reports.isEmpty())
		terminals << usable;	// neither terminals nor reports: one number
	const QVector<Set> places = terminals + reports;

	std::stable_sort(terminals.begin(), terminals.end(), [](const Set &a, const Set &b) {
		return std::make_pair(a.size(), *a.begin()) < std::make_pair(b.size(), *b.begin());
	});
	Set stay;
	for (const Set &place : terminals)
	{
		if (meets(place, stay))
			continue;
		// One already visible, then the wire that serves more places, then
		// the longest, then the first
		auto merit = [&](int i) {
			const auto serves = std::count_if(places.begin(), places.end(), [&](const Set &p) {
				return p.count(i) && !meets(p, stay);
			});
			return std::make_tuple(visible.count(i), serves, wires[i].length, -i);
		};
		stay.insert(*std::max_element(place.begin(), place.end(), [&](int a, int b) {
			return merit(a) < merit(b);
		}));
	}

	// Every report has its own number, if one of its wires is still free
	QVector<QVector<int>> choices;
	QVector<int> order;
	for (const Set &report : reports)
	{
		const Set free = without(report, stay);
		QVector<int> v(free.begin(), free.end());
		std::stable_sort(v.begin(), v.end(), [&](int a, int b) {
			return std::make_tuple(!visible.count(a), -wires[a].length, a)
				 < std::make_tuple(!visible.count(b), -wires[b].length, b);
		});
		order << int(choices.size());
		choices << v;
	}
	std::stable_sort(order.begin(), order.end(), [&](int a, int b) {
		return std::make_pair(choices[a].size(), *reports[a].begin())
			 < std::make_pair(choices[b].size(), *reports[b].begin());
	});
	const Set given = match(order, choices);
	stay.insert(given.begin(), given.end());
	return stay;
}

} // namespace

WireNumbers::Changes WireNumbers::tidy(const QVector<SymbolKind> &symbols,
									   const QVector<Wire> &wires)
{
	QMap<QString, Set> by_number;
	QMap<int, QSet<QString>> numbers_at;	// symbol -> numbers of its wires
	for (int i = 0; i < wires.size(); ++i)
	{
		const Wire &w = wires[i];
		if (w.number.isEmpty())
			continue;
		by_number[w.number].insert(i);
		numbers_at[w.first.symbol] << w.number;
		numbers_at[w.second.symbol] << w.number;
	}

	Changes changes;
	for (const Set &same : std::as_const(by_number))
	{
		// Joined through the symbols too: a terminal has the same number
		// on both sides
		QMap<int, Set> at_symbol;
		for (int i : same) {
			at_symbol[wires[i].first.symbol].insert(i);
			at_symbol[wires[i].second.symbol].insert(i);
		}
		const auto groups = connected(same, QVector<Set>(at_symbol.cbegin(), at_symbol.cend()));
		for (const Set &group : groups)
		{
			Set before;
			for (int i : group)
				if (wires[i].visible)
					before.insert(i);
			// A hidden number is shown only if none of its group is visible:
			// otherwise somebody may have hidden it on purpose
			Set ready = before.empty() ? group : Set();
			if (before.size() < 2 && ready.empty())
				continue;

			const Places places = placesOf(group, symbols, wires, numbers_at);
			Set visible = before;
			// Until nothing changes: a number shown again may make another
			// one superfluous
			for (int pass = 0; pass < 5; ++pass)
			{
				const Set stay = choose(places, visible, ready, wires);
				if (stay == visible)
					break;
				ready.insert(visible.begin(), visible.end());
				ready = without(ready, stay);
				visible = stay;
			}
			for (int i : without(before, visible))
				changes.hide << i;
			for (int i : without(visible, before))
				changes.show << i;
		}
	}
	std::sort(changes.hide.begin(), changes.hide.end());
	std::sort(changes.show.begin(), changes.show.end());
	return changes;
}
