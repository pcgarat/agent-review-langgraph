import { Descriptions, Typography } from 'antd'

import { reviewFacts, type ReviewAccount } from '@/panels/desk/reviewFacts'

export function ReviewFacts({ account }: { account: ReviewAccount | null }) {
  const rows = reviewFacts(account)
  return (
    <div>
      <Typography.Title level={5} style={{ marginTop: 0 }}>
        La review
      </Typography.Title>
      <Descriptions
        column={1}
        size="small"
        items={rows.map((row) => ({
          key: row.label,
          label: row.label,
          children:
            row.href != null ? (
              <Typography.Link href={row.href} target="_blank" rel="noreferrer">
                {row.value}
              </Typography.Link>
            ) : (
              row.value
            ),
        }))}
      />
    </div>
  )
}
