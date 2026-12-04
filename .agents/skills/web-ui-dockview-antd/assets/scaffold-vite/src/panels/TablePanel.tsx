import { useMemo, useState } from 'react';
import { Flex, Input, Table, Tag, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { IDockviewPanelProps } from 'dockview-react';
import type { TableParams } from '../workspace/types';

interface Row {
  id: string;
  name: string;
  status: 'running' | 'stopped' | 'error';
  cpu: number;
}

const DATA: Row[] = [
  { id: 'c1', name: 'forge-neo', status: 'running', cpu: 12 },
  { id: 'c2', name: 'postgres', status: 'running', cpu: 3 },
  { id: 'c3', name: 'redis', status: 'stopped', cpu: 0 },
  { id: 'c4', name: 'worker', status: 'error', cpu: 0 },
];

const STATUS_COLOR: Record<Row['status'], string> = {
  running: 'green',
  stopped: 'default',
  error: 'red',
};

export function TablePanel({ params }: IDockviewPanelProps<TableParams>) {
  const [query, setQuery] = useState('');

  const rows = useMemo(
    () => DATA.filter((row) => row.name.toLowerCase().includes(query.toLowerCase())),
    [query],
  );

  const columns: ColumnsType<Row> = [
    { title: 'Nombre', dataIndex: 'name', sorter: (a, b) => a.name.localeCompare(b.name) },
    {
      title: 'Estado',
      dataIndex: 'status',
      filters: Object.keys(STATUS_COLOR).map((status) => ({ text: status, value: status })),
      onFilter: (value, record) => record.status === value,
      render: (status: Row['status']) => <Tag color={STATUS_COLOR[status]}>{status}</Tag>,
    },
    { title: 'CPU %', dataIndex: 'cpu', align: 'right', sorter: (a, b) => a.cpu - b.cpu },
  ];

  return (
    <Flex vertical gap="small" style={{ height: '100%', minHeight: 0 }}>
      <Flex gap="small" align="center" style={{ padding: 12 }}>
        <Typography.Text type="secondary">
          Recurso: <Typography.Text code>{params.resource}</Typography.Text>
        </Typography.Text>
        <Input.Search
          allowClear
          placeholder="Filtrar por nombre"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          style={{ maxWidth: 280 }}
        />
      </Flex>
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto', paddingInline: 12 }}>
        <Table<Row>
          rowKey="id"
          size="small"
          columns={columns}
          dataSource={rows}
          pagination={false}
          scroll={{ x: 'max-content' }}
        />
      </div>
    </Flex>
  );
}
