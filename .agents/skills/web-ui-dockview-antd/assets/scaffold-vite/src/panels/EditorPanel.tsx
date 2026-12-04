import { Button, Card, Flex, Form, Input, Select, Typography } from 'antd';
import { SaveOutlined } from '@ant-design/icons';
import type { IDockviewPanelProps } from 'dockview-react';
import { useEffect } from 'react';
import type { EditorParams } from '../workspace/types';

interface EditorValues {
  title: string;
  content: string;
  language: string;
}

export function EditorPanel({ api, params }: IDockviewPanelProps<EditorParams>) {
  const [form] = Form.useForm<EditorValues>();

  // El título de la pestaña se deriva del estado del panel, no se duplica en el store.
  useEffect(() => {
    api.setTitle(params.label);
  }, [api, params.label]);

  const onFinish = (values: EditorValues) => {
    const label = values.title || params.label;
    api.updateParameters({ ...params, label });
    api.setTitle(label);
  };

  return (
    <div className="panel-body">
      <Form
        form={form}
        layout="vertical"
        onFinish={onFinish}
        initialValues={{
          title: params.label,
          content: '',
          language: params.language ?? 'typescript',
        }}
      >
        <Flex gap="small" align="flex-end">
          <Form.Item name="title" label="Título" rules={[{ required: true }]} style={{ flex: 1 }}>
            <Input allowClear />
          </Form.Item>
          <Form.Item name="language" label="Lenguaje" style={{ width: 160 }}>
            <Select
              options={[
                { value: 'typescript', label: 'TypeScript' },
                { value: 'python', label: 'Python' },
                { value: 'yaml', label: 'YAML' },
              ]}
            />
          </Form.Item>
        </Flex>

        <Form.Item name="content" label="Contenido">
          <Input.TextArea autoSize={{ minRows: 12, maxRows: 28 }} placeholder="Escribe aquí…" />
        </Form.Item>

        <Button type="primary" htmlType="submit" icon={<SaveOutlined />}>
          Guardar
        </Button>
      </Form>

      <Card size="small" variant="borderless" style={{ marginTop: 16 }}>
        <Typography.Text type="secondary">
          Panel <Typography.Text code>{api.id}</Typography.Text> · parámetros serializados con el layout.
        </Typography.Text>
      </Card>
    </div>
  );
}
