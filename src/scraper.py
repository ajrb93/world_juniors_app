import pandas as pd
import numpy as np
import requests
import os

# PATH CONFIGURATION
DYNAMIC_DIR = 'data/dynamic/Stats_CY'
MASTER_FILE = 'data/dynamic/Final_Master_Dataset.csv'
os.makedirs(DYNAMIC_DIR, exist_ok=True)

def get_api(url):
    headers = {
        'User-Agent': 'Mozilla/5.0',
        'Accept': 'application/json'}

    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()

    return response.json()

def extract_schedule_list(tournament_id):
    data = get_api('https://game-center-api.iihf.com/game-center/tournaments/'+tournament_id+'/schedule')
    completed_games = [game['number'] for game in data['games'] if game['status'] == 'completed']

    return completed_games

def extract_game_players(data):
    players = []

    for team_side in ['home', 'guest']:
        team_code = data['homeTeamCode'] if team_side == 'home' else data['guestTeamCode']

        for player in data[team_side]:
            players.append({
                'Game': data['number'],
                'Team': team_code,
                'Player_ID': player['playerId'],
                'First_Name': player['givenName'],
                'Last_Name': player['familyName'],
                'Position': player['position'],
                'Number': player['number'],
                'Line': player['line'],
                'Slot': player['slot'],
                'Starting': player['starting'],
                'Substitute': player['substitute']
            })

    return pd.DataFrame(players)

def extract_game_events(data):
    events = []

    for event in data['events']:
        shot = event.get('shot', {})

        events.append({
            'Game': data['number'],
            'Home_Team': data['homeTeamCode'],
            'Away_Team': data['guestTeamCode'],
            'Event_ID': event.get('id'),
            'Period': event.get('period'),
            'Time': event.get('time'),
            'Team': event.get('teamCode'),
            'Type': event.get('type'),
            'Code': event.get('code'),
            'Player_ID': event.get('playerId'),
            'Assist_IDs': event.get('assistIds', []),
            'Detail': event.get('detail'),
            'Shot_X': shot.get('x'),
            'Shot_Y': shot.get('y'),
            'Penalty_Minutes': event.get('penaltyMinutes'),
            'Penalty_Reason': event.get('penaltyReason'),
            'Home_Score': event.get('homeScore'),
            'Away_Score': event.get('guestScore'),
            'Situation': event.get('situation')
        })

    return pd.DataFrame(events)

def run_pipeline():
    tournament_id = '781'
    year = 2027
    schedule_list = extract_schedule_list(tournament_id)
    print(schedule_list)

    current_year = []
    for i in schedule_list:
        lineup = get_api('https://game-center-api.iihf.com/game-center/tournaments/'+tournament_id+'/games/'+str(i)+'/lineups')
        lineup = extract_game_players(lineup)[['Game','Team','Player_ID','First_Name','Last_Name','Position']]

        events = get_api('https://game-center-api.iihf.com/game-center/tournaments/'+tournament_id+'/games/'+str(i)+'/events')
        events = extract_game_events(events)
        events = events[events.Code == 'GOL']
        events_goals = events.Player_ID.values
        events_assists = events.Assist_IDs.explode().dropna().values

        if events.Home_Score.max() == events.Away_Score.max():
            gwg = []
        elif events.Home_Score.max() > events.Away_Score.max():
            gwg = events[events.Home_Score == (events.Away_Score.max() + 1)].head(1).Player_ID.values
        elif events.Home_Score.max() < events.Away_Score.max():
            gwg = events[events.Away_Score == (events.Home_Score.max() + 1)].head(1).Player_ID.values
        else:
            gwg = []

        lineup[['g','a','gwg']] = 0
        lineup.g += lineup.Player_ID.map(pd.Series(events_goals).value_counts()).fillna(0)
        lineup.a += lineup.Player_ID.map(pd.Series(events_assists).value_counts()).fillna(0)
        lineup.gwg += lineup.Player_ID.map(pd.Series(gwg).value_counts()).fillna(0)
        lineup['name'] = lineup.Last_Name + ' ' + lineup.First_Name
        lineup['p'] = lineup.g + lineup.a
        current_year.append(lineup)

    current_year = pd.concat((current_year)).rename(columns={'Game':'game_id','Team':'team','Position':'pos'}).drop(columns=['Player_ID','First_Name','Last_Name'])
    current_year['year'] = year
    matchups = current_year.groupby('game_id').team.unique().apply(lambda x: '-'.join(x)).str.lower()
    current_year['matchup'] = current_year['game_id'].map(matchups)
    current_year['FP'] = (current_year.g*1.5+ current_year.a+ current_year.gwg*3)
    current_year.to_csv(MASTER_FILE, index=False)
    print(f"Pipeline Complete: {MASTER_FILE} updated.")

def transform_final_dataset():
    dynamic_master_path = 'data/dynamic/Final_Master_Dataset.csv'
    if os.path.exists(dynamic_master_path):
        print(f"Loading existing data from {dynamic_master_path}")
        current = pd.read_csv(dynamic_master_path)
    else:
        print("First run: Final_Master_Dataset.csv not found. Creating empty template.")
        current = pd.DataFrame(columns=['year','name','game_id'])
    historical = pd.read_csv('data/static/Stats_Historical.csv')
    rosters = pd.read_csv('data/static/Rosters_Full.csv')
    draft = pd.read_csv('data/static/DraftResults.txt',index_col=False) 

    cols_to_drop = ['Pos','Pos_ID','Unnamed: 0.1','Unnamed: 0','tot','shf']
    current = current.drop(columns=[c for c in cols_to_drop if c in current.columns])
    historical = historical.drop(columns=[c for c in historical.columns if 'Unnamed' in c])
    
    current = current[~current.year.isin(historical.year.unique())]
    stats = pd.concat((current, historical))

    rosters = rosters.drop(columns=[c for c in rosters.columns if 'Unnamed' in c])
    stats = stats.merge(rosters, how='left')
    df = stats.merge(draft, how='left')

    df.loc[(~df.fantasyplayer.isna()) & (df.game_start > df.game_id), 'fantasyplayer'] = np.nan 
    df.loc[df.game_start == 0, 'draft_type'] = 'Initial'
    df.loc[(df.game_start >= 25) & ~(df.fantasyplayer.isna()), 'draft_type'] = 'Secondary'
    df = df.fillna('')

    df.to_csv('data/dynamic/Final_Master_Dataset.csv', index=False)
    print("Final visualization dataset created: data/dynamic/Final_Master_Dataset.csv")

if __name__ == "__main__":
    run_pipeline() 
    transform_final_dataset()