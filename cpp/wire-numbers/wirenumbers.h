// SPDX-License-Identifier: GPL-2.0-or-later
// Written with Claude (Anthropic), from numeri_fili.py of QET Toolkit.
#ifndef WIRENUMBERS_H
#define WIRENUMBERS_H

#include <QString>
#include <QVector>

/**
	Which wire numbers stay visible when many wires of a folio carry the
	same number: one at each terminal and at each folio report, none of the
	others. Nothing is drawn and nothing is changed here: the caller gives
	the wires of one folio and gets the ones to hide and to show.
*/
namespace WireNumbers
{
	enum class SymbolKind {
		Other,		///< a coil, a contact, a motor...
		Terminal,	///< a terminal of a terminal strip
		Report		///< a folio report, coming or going
	};

	/// One end of a wire
	struct End {
		int symbol;		///< index in the list of symbols
		int point;		///< which connection point of that symbol
	};

	struct Wire {
		QString number;		///< empty if the wire has none
		End first;
		End second;
		double length;		///< the longer wire is preferred
		bool visible;		///< is its number shown now?
	};

	/// Indexes in the list of wires, in ascending order
	struct Changes {
		QVector<int> hide;
		QVector<int> show;
	};

	/**
		@param symbols the kind of each symbol of the folio
		@param wires every wire of the folio, also the ones without a number
		@return what to change; empty if the folio is already tidy
	*/
	Changes tidy(const QVector<SymbolKind> &symbols, const QVector<Wire> &wires);
}

#endif // WIRENUMBERS_H
