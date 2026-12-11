"use client";

// A bounded VIA table: about 8 rows, then it scrolls inside its card under a sticky header.
// Rows can be selectable: a click calls onSelect(row) and marks the row; detail opens in a panel, never inline.
import { useMemo } from "react";
import { Table, TableHead, TableBody, HeaderRow, HeaderCell, Row, Cell, useTable, TanStack } from "@via-ds/components/table";
import styles from "./ui.module.css";

export default function BoundedTable({ columns, rows, rowKey, onSelect, selectedKey, rowClassName, label }) {
  // Stable column definitions while `columns` is the same array: a cell renderer with a new identity on every render makes
  // React remount the cell, which closes a dialog opened from inside a row (the Customers page polls its rows every 2 s).
  const defs = useMemo(() => columns.map((c) => ({
    id: c.key,
    accessorFn: (row) => row,
    header: c.header,
    align: c.align,
    cell: (info) => c.cell(info.getValue()),
  })), [columns]);
  // Rows keep their identity by key, not by position: a row that moves down (a new one arrived above it) is the same row.
  const table = useTable({ data: rows, columns: defs, getRowId: (row) => String(rowKey(row)) });
  return (
    <div className={`${styles.tableWrap} table-wrap`}>
      <Table table={table} aria-label={label}>
        <TableHead isSticky>
          {table.getHeaderGroups().map((group) => (
            <HeaderRow key={group.id}>
              {group.headers.map((header) => (
                <HeaderCell key={header.id} header={header}>
                  {TanStack.flexRender(header.column.columnDef.header, header.getContext())}
                </HeaderCell>
              ))}
            </HeaderRow>
          ))}
        </TableHead>
        <TableBody>
          {table.getRowModel().rows.map((row) => {
            const key = rowKey(row.original);
            const classes = [onSelect && styles.selectable, key === selectedKey && styles.selected, rowClassName?.(row.original)]
              .filter(Boolean)
              .join(" ");
            return (
              <Row
                key={key}
                row={row}
                className={classes}
                data-key={key}
                onClick={onSelect ? () => onSelect(row.original) : undefined}
              >
                {row.getVisibleCells().map((cell) => (
                  <Cell key={cell.id} cell={cell}>
                    {TanStack.flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </Cell>
                ))}
              </Row>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
