-- The score rules agreed on 24 December 2026, after the team's PDF test (D-48 to D-56).
-- Run once, after 001_init.sql. Then never edit it.
begin;

-- Grab can expect to reach at most this part of the people at an event
alter table public.rules_versions add column reach_percent smallint not null default 50 check (reach_percent between 1 and 100);
-- another type is shown to staff as a missed rule. Admins can change the list
alter table public.rules_versions add column event_types text[] not null
  default '{Festival,Concert,Sports,University,Conference,Exhibition,Market,Community}';
-- all 25 provinces and cities. Preah Sihanouk province is written as Sihanoukville
alter table public.rules_versions alter column cities set default
  '{Banteay Meanchey,Battambang,Kampong Cham,Kampong Chhnang,Kampong Speu,Kampong Thom,Kampot,Kandal,Kep,Koh Kong,Kratie,Mondulkiri,Oddar Meanchey,Pailin,Phnom Penh,Preah Vihear,Prey Veng,Pursat,Ratanakiri,Siem Reap,Sihanoukville,Stung Treng,Svay Rieng,Takeo,Tboung Khmum}';
comment on column public.rules_versions.min_people is 'Compared with the people Grab can reach, so 500 means 1,000 expected people';

-- a new version with the new lists. It keeps the weights and limits you have now, and old requests keep their score
insert into public.rules_versions(audience_fit, mobility_demand, measurable_value, brand_visibility, min_weeks, min_people, low_score_below)
  select audience_fit, mobility_demand, measurable_value, brand_visibility, min_weeks, min_people, low_score_below
  from public.rules_versions order by version desc limit 1;
commit;
