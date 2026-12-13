-- Old Sept-2026 Cheer Squad tables (cheer_links, cheer_events), replaced by
-- cheer_pairs / cheer_messages in 20261213100000_cheer_squad.sql.
-- Both were empty when dropped on live (13 Dec 2026, approved by Rommel).
-- No CASCADE: fails if anything else depends on them.
drop table if exists public.cheer_events;
drop table if exists public.cheer_links;
